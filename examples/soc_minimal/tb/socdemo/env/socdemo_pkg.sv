// socdemo 环境：激励全部来自 C（经桥访问 MMIO），每条通路只做被动观测，
// 一个联合检查器把 APB 配置、两个 SRAM 端口、描述符链与中断线串起来判一致性。
package socdemo_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  import dvstack_pkg::*;
  import dvstack_vip_apb_pkg::*;

  // ---------------- 统一观测事务 ----------------
  class socdemo_obs extends uvm_sequence_item;
    typedef enum int { OBS_APB, OBS_MEM, OBS_IRQ } kind_e;

    kind_e     kind;
    bit        write;
    bit        master;   // OBS_MEM：0 = cpu 端口，1 = dma 端口
    bit [31:0] addr;
    bit [31:0] wdata;
    bit [31:0] rdata;
    bit        slverr;
    realtime   t;

    `uvm_object_utils(socdemo_obs)

    function new(string name = "socdemo_obs");
      super.new(name);
    endfunction

    function string convert2string();
      case (kind)
        OBS_APB: return $sformatf("APB %s addr=0x%08h wdata=0x%08h rdata=0x%08h slverr=%0b t=%0t",
                                  write ? "WR" : "RD", addr, wdata, rdata, slverr, t);
        OBS_MEM: return $sformatf("MEM %s master=%s addr=0x%03h wdata=0x%08h rdata=0x%08h t=%0t",
                                  write ? "WR" : "RD", master ? "dma" : "cpu", addr, wdata, rdata, t);
        default: return $sformatf("IRQ t=%0t", t);
      endcase
    endfunction
  endclass

  // ---------------- VIP 适配器 ----------------
  class socdemo_apb_adapter extends dvstack_vip_adapter #(apb_txn, socdemo_obs);
    `uvm_component_utils(socdemo_apb_adapter)

    function new(string name = "apb_adp", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function socdemo_obs convert(apb_txn v);
      socdemo_obs d = socdemo_obs::type_id::create("d");
      d.kind   = socdemo_obs::OBS_APB;
      d.write  = v.write;
      d.addr   = v.addr;
      d.wdata  = v.wdata;
      d.rdata  = v.rdata;
      d.slverr = v.slverr;
      d.t      = $realtime;
      return d;
    endfunction
  endclass

  // ---------------- SRAM 端口观测 ----------------
  class socdemo_mem_monitor extends dvstack_monitor_base #(socdemo_obs);
    `uvm_component_utils(socdemo_mem_monitor)
    virtual socdemo_mem_if vif;   // 由 agent 在 create_monitor() 里赋值
    bit                  master;

    function new(string name = "mem_mon", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual task observe(output socdemo_obs t);
      t = null;
      @(posedge vif.clk);
      if (vif.valid === 1'b1 && vif.ready === 1'b1) begin
        t        = socdemo_obs::type_id::create("t");
        t.kind   = socdemo_obs::OBS_MEM;
        t.master = master;
        t.write  = vif.we;
        t.addr   = {22'b0, vif.addr};
        t.wdata  = vif.wdata;
        t.rdata  = vif.rdata;
        t.t      = $realtime;
      end
    endtask
  endclass

  class socdemo_mem_agent extends dvstack_agent_base #(socdemo_obs, socdemo_obs);
    `uvm_component_utils(socdemo_mem_agent)
    virtual socdemo_mem_if vif;   // 由 env 在创建后直接赋值
    bit                  master;

    function new(string name = "mem_agt", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function dvstack_monitor_base #(socdemo_obs) create_monitor();
      socdemo_mem_monitor m = socdemo_mem_monitor::type_id::create("mem_mon", this);
      m.vif    = vif;
      m.master = master;
      return m;
    endfunction
  endclass

  // ---------------- 中断观测 ----------------
  class socdemo_irq_monitor extends dvstack_monitor_base #(socdemo_obs);
    `uvm_component_utils(socdemo_irq_monitor)
    virtual socdemo_irq_if vif;   // 由 agent 在 create_monitor() 里赋值
    bit                   prev = 1'b0;

    function new(string name = "irq_mon", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual task observe(output socdemo_obs t);
      t = null;
      @(posedge vif.clk);
      if (vif.irq === 1'b1 && prev === 1'b0) begin
        t      = socdemo_obs::type_id::create("t");
        t.kind = socdemo_obs::OBS_IRQ;
        t.t    = $realtime;
      end
      prev = vif.irq;
    endtask
  endclass

  class socdemo_irq_agent extends dvstack_agent_base #(socdemo_obs, socdemo_obs);
    `uvm_component_utils(socdemo_irq_agent)
    virtual socdemo_irq_if vif;   // 由 env 在创建后直接赋值

    function new(string name = "irq_agt", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function dvstack_monitor_base #(socdemo_obs) create_monitor();
      socdemo_irq_monitor m = socdemo_irq_monitor::type_id::create("irq_mon", this);
      m.vif = vif;
      return m;
    endfunction
  endclass

  // ---------------- 联合检查器 ----------------
  // 期望全部由观测推演：寄存器影子 + SRAM 影子 + 描述符链状态机 + 中断计数。
  class socdemo_joint_checker extends dvstack_checker_base #(socdemo_obs);
    `uvm_component_utils(socdemo_joint_checker)

    localparam int unsigned WORDS = 1024;

    // 寄存器影子
    bit [31:0] scratch = '0;
    bit [31:0] desc    = '0;
    bit        irq_en  = 1'b0;

    // SRAM 影子与两个主端口的写记录（写冲突 = 同一个字被两个主端口都写过）
    bit [31:0] mem   [WORDS];
    bit        w_cpu [WORDS];
    bit        w_dma [WORDS];

    // 描述符链推演：与 design/README.md 的 DMA 时序同构
    typedef enum int { D_IDLE, D_FETCH, D_RD, D_WR } dstate_e;
    dstate_e     dstate = D_IDLE;
    bit [9:0]    d_ptr  = '0;
    int unsigned d_idx  = 0;
    int unsigned d_cnt  = 0;
    bit [31:0]   d_src  = '0;
    bit [31:0]   d_dst  = '0;
    bit [31:0]   d_len  = '0;
    bit [31:0]   d_next = '0;
    bit [31:0]   d_hold = '0;

    // 活状态可见性：DMA 事件与 W1C 发生后的下一拍才对外可见，
    // 只有时刻严格早于观测时刻的变更才参与期望，避免同拍采样歧义
    typedef struct packed { bit busy; bit done; bit err; bit pend; } st_t;
    st_t     cur      = '0;
    st_t     nxt      = '0;
    st_t     pend_st  = '0;
    realtime pend_t   = -1.0;
    bit      has_pend = 1'b0;

    int unsigned irq_seen = 0;
    int unsigned irq_exp  = 0;
    string       why      = "";
    bit          why_set  = 1'b0;

    function new(string name = "chk", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    // 只记一次观测里的第一个原因；模型状态由各 check_* 继续推进，不因报错而脱同步
    function bit bad(string msg);
      if (!why_set) begin
        why     = msg;
        why_set = 1'b1;
      end
      return 1'b0;
    endfunction

    function void flush_state(realtime t);
      if (has_pend && pend_t < t) begin
        cur      = pend_st;
        has_pend = 1'b0;
      end
    endfunction

    function void push_state(realtime t);
      pend_t   = t;
      pend_st  = nxt;
      has_pend = 1'b1;
    endfunction

    virtual function bit check(socdemo_obs t);
      why     = "";
      why_set = 1'b0;
      flush_state(t.t);
      case (t.kind)
        socdemo_obs::OBS_APB: return check_apb(t);
        socdemo_obs::OBS_MEM: return check_mem(t);
        default:              return check_irq(t);
      endcase
    endfunction

    virtual function string item_str(socdemo_obs t);
      return {t.convert2string(), "  why: ", why};
    endfunction

    function bit check_apb(socdemo_obs t);
      bit        exp_err  = 1'b0;
      bit [31:0] exp_data = '0;
      bit        ok       = 1'b1;

      if (t.addr[1:0] != 2'b00) begin
        exp_err = 1'b1;
      end else if (t.addr <= 32'h0000_0014) begin
        case (t.addr)
          32'h0000_0000: begin
            exp_data = 32'h534F_4344;
            if (t.write) exp_err = 1'b1;
          end
          32'h0000_0004: exp_data = scratch;
          32'h0000_0008: exp_data = desc;
          32'h0000_000C: exp_data = {30'b0, irq_en, 1'b0};
          32'h0000_0010: exp_data = {31'b0, cur.pend};
          32'h0000_0014: begin
            exp_data = {29'b0, cur.err, cur.done, cur.busy};
            if (t.write) exp_err = 1'b1;
          end
          default: exp_err = 1'b1;
        endcase
      end else if (t.addr >= 32'h0000_1000 && t.addr <= 32'h0000_1FFC) begin
        if (!t.write) exp_data = mem[t.addr[11:2]];
      end else begin
        exp_err = 1'b1;
      end

      if (t.slverr != exp_err) ok = bad($sformatf("slverr=%0b expect=%0b", t.slverr, exp_err));
      if (!t.write && t.rdata != exp_data)
        ok = bad($sformatf("rdata=0x%08h expect=0x%08h", t.rdata, exp_data));
      // 影子跟随 DUT 实际是否接受这次写，期望不符由上面的比较报出
      if (t.write && !t.slverr) apply_apb_write(t);
      return ok;
    endfunction

    function void apply_apb_write(socdemo_obs t);
      case (t.addr)
        32'h0000_0004: scratch = t.wdata;
        32'h0000_0008: desc    = t.wdata;
        32'h0000_000C: begin
          irq_en = t.wdata[1];
          // start 只在 DMA 空闲时生效；窗口写由 cpu 端口观测更新影子
          if (t.wdata[0] && dstate == D_IDLE) begin
            nxt.done = 1'b0;
            nxt.err  = 1'b0;
            nxt.busy = 1'b1;
            dstate   = D_FETCH;
            d_ptr    = desc[11:2];
            d_idx    = 0;
            push_state(t.t);
          end
        end
        32'h0000_0010: begin
          if (t.wdata[0]) begin
            nxt.pend = 1'b0;
            push_state(t.t);
          end
        end
        default: ;
      endcase
    endfunction

    function bit check_mem(socdemo_obs t);
      bit [9:0] a  = t.addr[9:0];
      bit       ok = 1'b1;
      if (t.master) return check_dma(t);
      if (t.write) begin
        if (w_dma[a]) ok = bad("write conflict: word already written by the dma port");
        w_cpu[a] = 1'b1;
        mem[a]   = t.wdata;
      end else if (t.rdata != mem[a]) begin
        ok = bad($sformatf("rdata=0x%08h expect=0x%08h", t.rdata, mem[a]));
      end
      return ok;
    endfunction

    function bit check_dma(socdemo_obs t);
      bit [9:0] exp_addr;
      bit [9:0] a  = t.addr[9:0];
      bit       ok = 1'b1;

      case (dstate)
        D_IDLE: return bad("dma port access while the chain is idle");
        D_FETCH: begin
          exp_addr = d_ptr + d_idx;
          if (t.write) ok = bad("descriptor fetch must be a read");
          if (a != exp_addr)
            ok = bad($sformatf("fetch addr=0x%03h expect=0x%03h", a, exp_addr));
          if (t.rdata != mem[exp_addr])
            ok = bad($sformatf("fetch rdata=0x%08h expect=0x%08h", t.rdata, mem[exp_addr]));
          if (!t.write) begin
            case (d_idx)
              0:       d_src  = t.rdata;
              1:       d_dst  = t.rdata;
              2:       d_len  = t.rdata;
              default: d_next = t.rdata;
            endcase
          end
          if (d_idx == 3) begin
            d_idx = 0;
            if (d_len == 32'h0) begin
              nxt.err  = 1'b1;
              nxt.busy = 1'b0;
              dstate   = D_IDLE;
              push_state(t.t);
            end else begin
              d_cnt  = 0;
              dstate = D_RD;
            end
          end else begin
            d_idx++;
          end
        end
        D_RD: begin
          exp_addr = d_src[11:2] + d_cnt;
          if (t.write) ok = bad("transfer source access must be a read");
          if (a != exp_addr)
            ok = bad($sformatf("src addr=0x%03h expect=0x%03h", a, exp_addr));
          if (t.rdata != mem[exp_addr])
            ok = bad($sformatf("src rdata=0x%08h expect=0x%08h", t.rdata, mem[exp_addr]));
          if (!t.write) d_hold = t.rdata;
          dstate = D_WR;
        end
        default: begin   // D_WR
          exp_addr = d_dst[11:2] + d_cnt;
          if (!t.write) ok = bad("transfer destination access must be a write");
          if (a != exp_addr)
            ok = bad($sformatf("dst addr=0x%03h expect=0x%03h", a, exp_addr));
          if (t.wdata != d_hold)
            ok = bad($sformatf("dst wdata=0x%08h expect=0x%08h", t.wdata, d_hold));
          if (t.write) begin
            if (w_cpu[a]) ok = bad("write conflict: word already written by the cpu port");
            w_dma[a] = 1'b1;
            mem[a]   = t.wdata;
          end
          if (d_cnt + 1 == d_len) begin
            d_cnt = 0;
            if (d_next == 32'h0) begin
              nxt.busy = 1'b0;
              nxt.done = 1'b1;
              if (irq_en) begin
                nxt.pend = 1'b1;
                irq_exp++;
              end
              dstate = D_IDLE;
            end else begin
              d_ptr  = d_next[11:2];
              d_idx  = 0;
              dstate = D_FETCH;
            end
            push_state(t.t);
          end else begin
            d_cnt++;
            dstate = D_RD;
          end
        end
      endcase
      return ok;
    endfunction

    function bit check_irq(socdemo_obs t);
      irq_seen++;
      if (irq_seen > irq_exp)
        return bad($sformatf("unexpected irq: seen=%0d expected=%0d", irq_seen, irq_exp));
      return 1'b1;
    endfunction

    // 收尾一致性：C 线程结束后由 test 调用
    function void final_check();
      `uvm_info("SOCDEMO", $sformatf("final: irq_seen=%0d irq_exp=%0d dma_idle=%0b",
                                      irq_seen, irq_exp, dstate == D_IDLE), UVM_LOW)
      if (irq_seen != irq_exp) begin
        dvstack_metrics::inc_mismatch("IRQ");
        `uvm_error("SOCDEMO", $sformatf("irq count mismatch: seen=%0d expected=%0d",
                                        irq_seen, irq_exp))
      end
      if (dstate != D_IDLE) begin
        dvstack_metrics::inc_mismatch("DMA");
        `uvm_error("SOCDEMO", "dma chain is still active at the end of the test")
      end
    endfunction
  endclass

  // ---------------- cfg ----------------
  class socdemo_cfg extends dvstack_cfg_base;
    int unsigned wait_cycles = 200000;
    `uvm_object_utils(socdemo_cfg)

    function new(string name = "socdemo_cfg");
      super.new(name);
    endfunction

    virtual function void apply_cfg();
      void'(dvstack_plusargs::get_cfg_int("WAIT_CYCLES", wait_cycles));
    endfunction
  endclass

  // ---------------- C 驱动桥 ----------------
  // C 线程只发 MMIO 请求；APB3 两相时序在这里完成，VIP agent 只做被动观测。
  class socdemo_c_bridge extends dvstack_c_bridge_base;
    `uvm_component_utils(socdemo_c_bridge)
    virtual dvstack_vip_apb_if vif;   // 由 env 在创建后直接赋值
    virtual dvstack_clk_rst_if cr_vif;

    function new(string name = "cbridge", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual task wait_ready();
      wait (cr_vif.rst_n === 1'b1);
    endtask

    virtual task wait_tick();
      @(negedge vif.clk);
    endtask

    virtual task c_write32(int unsigned addr, int unsigned data);
      @(negedge vif.clk);
      vif.psel    <= 1'b1;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b1;
      vif.paddr   <= addr;
      vif.pwdata  <= data;
      @(negedge vif.clk);
      vif.penable <= 1'b1;
      @(negedge vif.clk);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
    endtask

    virtual task c_read32(int unsigned addr, output int unsigned data);
      @(negedge vif.clk);
      vif.psel    <= 1'b1;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
      vif.paddr   <= addr;
      @(negedge vif.clk);
      vif.penable <= 1'b1;
      @(posedge vif.clk);   // access 握手拍取 prdata，与 VIP monitor 同拍
      data = vif.prdata;
      @(negedge vif.clk);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
    endtask
  endclass

  // ---------------- env ----------------
  class socdemo_env extends dvstack_base_env;
    `uvm_component_utils(socdemo_env)
    apb_agent            apb_agt;
    socdemo_apb_adapter  apb_adp;
    socdemo_mem_agent    mem_cpu_agt;
    socdemo_mem_agent    mem_dma_agt;
    socdemo_irq_agent    irq_agt;
    socdemo_joint_checker chk;
    socdemo_c_bridge     cbridge;
    virtual dvstack_vip_apb_if apb_vif;     // 由 test 在创建后直接赋值
    virtual socdemo_mem_if     mem_cpu_vif;
    virtual socdemo_mem_if     mem_dma_vif;
    virtual socdemo_irq_if     irq_vif;
    virtual dvstack_clk_rst_if cr_vif;

    function new(string name = "env", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void create_components();
      apb_agt = apb_agent::type_id::create("apb_agt", this);
      apb_agt.vif    = apb_vif;
      apb_agt.active = 1'b0;   // SoC 层全部被动：APB 激励来自 c bridge
      apb_adp = socdemo_apb_adapter::type_id::create("apb_adp", this);
      mem_cpu_agt = socdemo_mem_agent::type_id::create("mem_cpu_agt", this);
      mem_cpu_agt.vif    = mem_cpu_vif;
      mem_cpu_agt.master = 1'b0;
      mem_dma_agt = socdemo_mem_agent::type_id::create("mem_dma_agt", this);
      mem_dma_agt.vif    = mem_dma_vif;
      mem_dma_agt.master = 1'b1;
      irq_agt = socdemo_irq_agent::type_id::create("irq_agt", this);
      irq_agt.vif = irq_vif;
      chk = socdemo_joint_checker::type_id::create("chk", this);
      cbridge = socdemo_c_bridge::type_id::create("cbridge", this);
      cbridge.vif    = apb_vif;
      cbridge.cr_vif = cr_vif;
      cbridge.cfg    = cfg;
    endfunction

    virtual function void connect_extra();
      apb_agt.mon.ap.connect(apb_adp.analysis_export);
      apb_adp.ap.connect(chk.act_imp);
      mem_cpu_agt.mon.ap.connect(chk.act_imp);
      mem_dma_agt.mon.ap.connect(chk.act_imp);
      irq_agt.mon.ap.connect(chk.act_imp);
    endfunction
  endclass
endpackage
