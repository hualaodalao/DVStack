// refsub 环境：全部继承 dvstack 骨架，只实现 hook。双通道：APB3 配置 + AXI4 数据。
package refsub_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  import dvstack_pkg::*;
  import refsub_ral_pkg::*;

  // C golden（c_cases/refsub/golden/refsub_golden.c）：配置寄存器语义的第二份真源
  import "DPI-C" function void refsub_model_write(input int unsigned addr, input int unsigned data);
  import "DPI-C" function int unsigned refsub_model_read(input int unsigned addr);

  typedef class refsub_env;

  // 定向 APB 访问三元组：写标志 / 地址 / 写入值
  typedef struct packed {
    bit        write;
    bit [7:0]  addr;
    bit [31:0] data;
  } refsub_apb_op_t;

  // 影子模型：配置寄存器 + FIFO，语义照 design/README.md；APB / AXI scoreboard 共用一份。
  // 两个 scoreboard 按事务观测顺序推进模型，所以并发场景只允许"安全流量"（见 README）。
  class refsub_model;
    bit [31:0]   scratch   = '0;
    bit [31:0]   fifo_q[$];
    int unsigned depth     = 8;
    int unsigned max_len   = 8;
    realtime     clk_ns    = 10.0;
    realtime     flush_at  = -1.0;    // flush 周期所在 posedge 的时刻；<0 表示当前没有在途 flush
    bit          flush_done = 1'b0;
    int unsigned flush_seq = 0;       // 每观察到一次 CTRL flush 写 +1，driver 用它把 beat 对到 flush 拍

    function new(int unsigned depth = 8, int unsigned max_len = 8);
      this.depth   = depth;
      this.max_len = max_len;
    endfunction

    // APB 侧在 access 拍观察到 CTRL.bit0=1：下一拍就是 flush 周期
    function void note_flush(realtime access_time);
      flush_at   = access_time + clk_ns;
      flush_done = 1'b0;
      flush_seq++;
    endfunction

    function bit in_flush(realtime t);
      return (flush_at >= 0.0) && (t >= flush_at) && (t < flush_at + clk_ns);
    endfunction

    // 推进到时刻 t；flush 周期结束后清空 FIFO。flush 拍当拍不推进，
    // 因为 DUT 在该拍才清指针，prdata 采到的仍是清之前的计数。
    function void advance(realtime t);
      if (flush_at >= 0.0 && !flush_done && t >= flush_at + clk_ns) begin
        fifo_q.delete();
        flush_done = 1'b1;
      end
    endfunction

    // AXI 事务参数合法性：与 refsub_axi_fifo 的 aw_legal / ar_legal 同源（AXAW=8）
    function bit legal(bit [7:0] addr, bit [7:0] len, bit [2:0] size, bit [1:0] burst);
      return (len <= max_len) && (size == 3'd2) && (burst == 2'b01) &&
             (addr[7:4] == 4'h0) && (addr[1:0] == 2'b00);
    endfunction

    // 写：只读寄存器与未映射地址写入忽略并回 SLVERR；CTRL.bit0 立即清空 FIFO
    function void apb_write(bit [7:0] addr, bit [31:0] data, output bit slverr);
      slverr = 1'b1;
      case (addr)
        8'h04: begin
          scratch = data;
          slverr  = 1'b0;
        end
        8'h0C: begin
          if (data[0]) fifo_q.delete();
          slverr = 1'b0;
        end
        default: ;
      endcase
    endfunction

    // 读：STATUS 是读时快照；flush 自清零，读回 0
    function void apb_read(bit [7:0] addr, output bit [31:0] data, output bit slverr);
      int unsigned cnt;
      data   = '0;
      slverr = 1'b0;
      case (addr)
        8'h00: data = 32'h5245_4653;
        8'h04: data = scratch;
        8'h08: begin
          cnt  = fifo_q.size();
          data = {16'h0, cnt[7:0], 6'h0, (cnt == depth), (cnt == 0)};
        end
        8'h0C: data = 32'h0;
        8'h10: data = max_len;
        default: slverr = 1'b1;
      endcase
    endfunction

    function bit fifo_push(bit [31:0] d);
      if (fifo_q.size() == depth) return 1'b0;
      fifo_q.push_back(d);
      return 1'b1;
    endfunction

    function bit fifo_pop(output bit [31:0] d);
      if (fifo_q.size() == 0) return 1'b0;
      d = fifo_q.pop_front();
      return 1'b1;
    endfunction
  endclass

  class refsub_apb_txn extends uvm_sequence_item;
    rand bit          write;
    rand bit [7:0]    addr;
    rand bit [31:0]   data;    // 写入值
    bit [31:0]        rdata;   // monitor 采样到的读回值
    bit               slverr;  // monitor 采样到的 PSLVERR
    realtime          t_access;   // access 拍时刻
    `uvm_object_utils(refsub_apb_txn)
    function new(string name = "refsub_apb_txn");
      super.new(name);
    endfunction
    function string convert2string();
      return $sformatf("write=%0b addr=0x%02h data=0x%08h rdata=0x%08h slverr=%0b",
                       write, addr, data, rdata, slverr);
    endfunction
  endclass

  // 一次 AXI 事务：AW+W+B 或 AR+R。并发时多个事务同时在途，观测侧按通道重组。
  class refsub_axi_txn extends uvm_sequence_item;
    rand bit        write;
    rand bit [1:0]  id;
    rand bit [7:0]  addr;
    rand bit [7:0]  len;
    rand bit [2:0]  size;
    rand bit [1:0]  burst;
    bit [31:0]      wdata[$];
    bit [3:0]       wstrb[$];
    bit             align_flush = 1'b0;   // 等 APB 的 CTRL flush 写被观察到后再发第一个 beat
    int unsigned    flush_seen = 0;       // 入队时观察到的 flush 计数，用来把 beat 对到 flush 拍
    // 观测侧
    int unsigned    acc_idx = 0;          // AW / AR 接受序号
    int unsigned    outstanding = 0;      // 完成瞬间仍在途的事务数（含本事务）
    bit             ooo = 1'b0;           // 完成时还有更早接受却未完成的跨 ID 读事务
    bit [31:0]      rdata[$];
    bit [1:0]       rresp[$];
    bit             rlast[$];
    bit [1:0]       rid;
    bit [1:0]       bid;
    bit [1:0]       bresp;
    realtime        t_req;                // AW / AR 握手时刻
    realtime        t_w[$];
    realtime        t_r[$];
    realtime        t_b;
    bit             w_full[$];            // 每个 W beat 采样到的 fifo_full
    bit             w_flush[$];
    bit             r_empty[$];           // 每个 R beat 采样到的 fifo_empty
    bit             r_flush[$];
    `uvm_object_utils(refsub_axi_txn)
    function new(string name = "refsub_axi_txn");
      super.new(name);
    endfunction
    function string convert2string();
      string s;
      s = $sformatf("write=%0b id=%0d addr=0x%02h len=%0d size=%0d burst=%0d",
                    write, id, addr, len, size, burst);
      if (write) begin
        foreach (wdata[i]) s = {s, $sformatf(" w[%0d]=0x%08h/%0h", i, wdata[i], wstrb[i])};
        s = {s, $sformatf(" bid=%0d bresp=%0d", bid, bresp)};
      end else begin
        foreach (rdata[i]) s = {s, $sformatf(" r[%0d]=0x%08h/%0d", i, rdata[i], rresp[i])};
        s = {s, $sformatf(" rid=%0d", rid)};
      end
      return s;
    endfunction
  endclass

  class refsub_cfg extends dvstack_cfg_base;
    int unsigned n_items = 8;
    int unsigned n_burst = 8;
    int unsigned n_out   = 4;
    mailbox #(refsub_axi_txn) done_mbx;   // scoreboard 比对完一笔事务后投递，序列据此等完成
    `uvm_object_utils(refsub_cfg)
    function new(string name = "refsub_cfg");
      super.new(name);
      done_mbx = new();
    endfunction
    virtual function void apply_cfg();
      void'(dvstack_plusargs::get_cfg_int("N_ITEMS", n_items));
      void'(dvstack_plusargs::get_cfg_int("N_BURST", n_burst));
      void'(dvstack_plusargs::get_cfg_int("N_OUT", n_out));
    endfunction
  endclass

  // ---------------- APB 通道 ----------------
  class refsub_apb_driver extends dvstack_driver_base #(refsub_apb_txn, refsub_apb_txn);
    `uvm_component_utils(refsub_apb_driver)
    virtual refsub_apb_if vif;
    uvm_analysis_port #(refsub_apb_txn) exp_ap;   // 驱动出去的期望 → scoreboard.exp_imp

    function new(string name = "apb_drv", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_extra();
      exp_ap = new("exp_ap", this);
    endfunction

    // negedge 置 setup 相，下一个 negedge 进 access 相，跨过一个 posedge 后撤回
    virtual task drive_item(refsub_apb_txn t);
      exp_ap.write(t);
      @(negedge vif.clk);
      vif.psel    <= 1'b1;
      vif.penable <= 1'b0;
      vif.pwrite  <= t.write;
      vif.paddr   <= t.addr;
      vif.pwdata  <= t.data;
      @(negedge vif.clk);
      vif.penable <= 1'b1;
      // 响应写回 req：RAL frontdoor（provides_responses=0）在 access 握手后读同一个 item
      @(posedge vif.clk);
      t.rdata  = vif.prdata;
      t.slverr = vif.pslverr;
      @(negedge vif.clk);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
    endtask
  endclass

  class refsub_apb_monitor extends dvstack_monitor_base #(refsub_apb_txn);
    `uvm_component_utils(refsub_apb_monitor)
    virtual refsub_apb_if vif;
    refsub_model model;

    function new(string name = "apb_mon", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    // 只在 access 相握手拍采样，一次访问一个事务；CTRL flush 写在这里喂给模型
    virtual task observe(output refsub_apb_txn t);
      t = null;
      @(posedge vif.clk);
      if (vif.psel && vif.penable && vif.pready) begin
        t = refsub_apb_txn::type_id::create("t");
        t.write  = vif.pwrite;
        t.addr   = vif.paddr;
        t.data   = vif.pwdata;
        t.rdata  = vif.prdata;
        t.slverr = vif.pslverr;
        t.t_access = $realtime;
        if (t.write && t.addr == 8'h0C && t.data[0]) model.note_flush(t.t_access);
      end
    endtask
  endclass

  class refsub_apb_agent extends dvstack_agent_base #(refsub_apb_txn, refsub_apb_txn);
    `uvm_component_utils(refsub_apb_agent)
    virtual refsub_apb_if vif;                    // 由 env 在创建后直接赋值
    refsub_model model;
    function new(string name = "apb_agt", uvm_component parent = null);
      super.new(name, parent);
    endfunction
    virtual function dvstack_monitor_base #(refsub_apb_txn) create_monitor();
      refsub_apb_monitor m = refsub_apb_monitor::type_id::create("apb_mon", this);
      m.vif   = vif;
      m.model = model;
      return m;
    endfunction
    virtual function dvstack_driver_base #(refsub_apb_txn, refsub_apb_txn) create_driver();
      refsub_apb_driver d = refsub_apb_driver::type_id::create("apb_drv", this);
      d.vif = vif;
      return d;
    endfunction
  endclass

  // ---------------- 寄存器模型 ----------------
  class refsub_apb_reg_adapter extends dvstack_reg_adapter_base #(refsub_apb_txn);
    `uvm_object_utils(refsub_apb_reg_adapter)

    function new(string name = "apb_reg_adapter");
      super.new(name);
    endfunction

    virtual function refsub_apb_txn create_txn(const ref uvm_reg_bus_op rw);
      refsub_apb_txn t = refsub_apb_txn::type_id::create("ral_txn");
      t.write = (rw.kind == UVM_WRITE);
      t.addr  = rw.addr[7:0];
      t.data  = rw.data[31:0];
      return t;
    endfunction

    virtual function void fill_op(refsub_apb_txn txn, ref uvm_reg_bus_op rw);
      if (rw.kind == UVM_READ) rw.data = {32'h0, txn.rdata};
      // APB 只读/未映射访问回 PSLVERR，寄存器模型按总线错误处理
      rw.status = txn.slverr ? UVM_NOT_OK : UVM_IS_OK;
    endfunction
  endclass

  class refsub_ral extends dvstack_ral_base;
    `uvm_component_utils(refsub_ral)
    refsub_apb_agent apb_agt;                    // 由 env 在创建后直接赋值

    function new(string name = "ral", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function uvm_reg_block create_model();
      refsub_regs m = new("refsub_regs");
      m.build();
      set_map_endianness(m, UVM_LITTLE_ENDIAN);
      return m;
    endfunction

    virtual function uvm_reg_adapter create_adapter();
      return refsub_apb_reg_adapter::type_id::create("apb_reg_adapter");
    endfunction

    virtual function uvm_sequencer_base get_sequencer();
      if (apb_agt == null) `uvm_fatal("REFSUB", "ral.apb_agt is not assigned by env")
      return apb_agt.sqr;
    endfunction
  endclass

  class refsub_apb_scoreboard extends dvstack_scoreboard_base #(refsub_apb_txn);
    `uvm_component_utils(refsub_apb_scoreboard)
    refsub_model model;

    function new(string name = "apb_sb", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    // 写事务只比 addr/data/slverr（写时 PRDATA 无意义）；读事务比 rdata/slverr
    virtual function bit compare(refsub_apb_txn expected, refsub_apb_txn actual);
      bit        exp_err;
      bit [31:0] exp_rdata;
      model.advance(actual.t_access);
      if ((expected.write != actual.write) || (expected.addr != actual.addr)) return 1'b0;
      if (actual.write) begin
        model.apb_write(actual.addr, actual.data, exp_err);
        refsub_model_write(actual.addr, actual.data);
        return (actual.data == expected.data) && (actual.slverr == exp_err);
      end
      model.apb_read(actual.addr, exp_rdata, exp_err);
      // STATUS 依赖 FIFO 计数，只有影子模型能算；其余配置寄存器的期望值以 C golden 为准
      if (actual.addr != 8'h08) exp_rdata = refsub_model_read(actual.addr);
      return (actual.rdata == exp_rdata) && (actual.slverr == exp_err);
    endfunction

    virtual function string item_str(refsub_apb_txn t);
      return t.convert2string();
    endfunction
  endclass

  class refsub_apb_coverage extends dvstack_coverage_base #(refsub_apb_txn);
    // coverpoint 只能引用 sample 参数或 module 级信号：引用外层 class 成员时
    // 5.050 会整组忽略（%Warning-COVERIGN），dv build --cov 会告警。
    covergroup cg_refsub_tp01_01 with function sample(bit [7:0] addr, bit slverr, bit write);
      option.per_instance = 1;
      cp_addr: coverpoint addr {
        bins id       = {8'h00};
        bins scratch  = {8'h04};
        bins status   = {8'h08};
        bins ctrl     = {8'h0C};
        bins maxlen   = {8'h10};
        bins unmapped = default;
      }
      cp_slverr: coverpoint slverr { bins ok = {1'b0}; bins err = {1'b1}; }
      cp_rw:     coverpoint write  { bins rd = {1'b0}; bins wr = {1'b1}; }
    endgroup
    `uvm_component_utils(refsub_apb_coverage)
    function new(string name = "apb_cov", uvm_component parent = null);
      super.new(name, parent);
      cg_refsub_tp01_01 = new();
    endfunction
    virtual function void sample(refsub_apb_txn t);
      cg_refsub_tp01_01.sample(t.addr, t.slverr, t.write);
    endfunction
  endclass

  // C 驱动桥：与 apb_driver 同构的两相时序，期望事务写进 apb_sb.exp_imp
  class refsub_c_bridge extends dvstack_c_bridge_base;
    `uvm_component_utils(refsub_c_bridge)
    virtual refsub_apb_if vif;
    virtual dvstack_clk_rst_if cr_vif;
    refsub_apb_scoreboard sb;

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
      refsub_apb_txn t = refsub_apb_txn::type_id::create("t");
      t.write = 1'b1;
      t.addr  = addr[7:0];
      t.data  = data;
      sb.exp_imp.write(t);
      @(negedge vif.clk);
      vif.psel    <= 1'b1;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b1;
      vif.paddr   <= addr[7:0];
      vif.pwdata  <= data;
      @(negedge vif.clk);
      vif.penable <= 1'b1;
      @(negedge vif.clk);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
    endtask

    virtual task c_read32(int unsigned addr, output int unsigned data);
      refsub_apb_txn t = refsub_apb_txn::type_id::create("t");
      t.write = 1'b0;
      t.addr  = addr[7:0];
      sb.exp_imp.write(t);
      @(negedge vif.clk);
      vif.psel    <= 1'b1;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
      vif.paddr   <= addr[7:0];
      @(negedge vif.clk);
      vif.penable <= 1'b1;
      @(posedge vif.clk);   // access 握手拍取 prdata，与 monitor 同拍
      data = vif.prdata;
      @(negedge vif.clk);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
    endtask
  endclass

  // ---------------- AXI 通道 ----------------
  // driver 只送请求不等响应：AW / W / AR 各一个线程，事务经 mailbox 传递，
  // 所以多个事务可以同时在途；W 归属顺序 = AW 接受顺序（w_q 由 AW 线程投递）。
  // 响应由 monitor 观测，完成记录由 scoreboard 比对后投 cfg.done_mbx，序列据此等完成。
  class refsub_axi_driver extends dvstack_driver_base #(refsub_axi_txn, refsub_axi_txn);
    `uvm_component_utils(refsub_axi_driver)
    virtual refsub_axi_if vif;
    refsub_model model;
    uvm_analysis_port #(refsub_axi_txn) exp_ap;
    mailbox #(refsub_axi_txn) aw_q;
    mailbox #(refsub_axi_txn) w_q;
    mailbox #(refsub_axi_txn) ar_q;
    bit threads_started = 1'b0;

    function new(string name = "axi_drv", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_extra();
      exp_ap = new("exp_ap", this);
      aw_q   = new();
      w_q    = new();
      ar_q   = new();
      vif.awvalid = 1'b0;
      vif.wvalid  = 1'b0;
      vif.wlast   = 1'b0;
      vif.arvalid = 1'b0;
      vif.bready  = 1'b1;
      vif.rready  = 1'b1;
    endfunction

    // 入队即返回：base 的 get_next_item → drive_item → item_done 因此不会卡在响应上
    virtual task drive_item(refsub_axi_txn t);
      if (!threads_started) begin
        threads_started = 1'b1;
        fork
          aw_thread();
          w_thread();
          ar_thread();
        join_none
      end
      t.flush_seen = model.flush_seq;
      if (t.write) aw_q.put(t);
      else         ar_q.put(t);
    endtask

    task aw_thread();
      refsub_axi_txn t;
      bit            have;
      have = 1'b0;
      forever begin
        if (!have) aw_q.get(t);
        @(negedge vif.clk);
        vif.awid    <= t.id;
        vif.awaddr  <= t.addr;
        vif.awlen   <= t.len;
        vif.awsize  <= t.size;
        vif.awburst <= t.burst;
        vif.awvalid <= 1'b1;
        do @(posedge vif.clk); while (!vif.awready);
        exp_ap.write(t);   // 期望顺序 = AW 接受顺序 = B 顺序
        w_q.put(t);
        // 队列里还有事务就下一拍接着发，否则撤 awvalid
        have = aw_q.try_get(t);
        if (!have) begin
          @(negedge vif.clk);
          vif.awvalid <= 1'b0;
        end
      end
    endtask

    task w_thread();
      refsub_axi_txn t;
      forever begin
        w_q.get(t);
        foreach (t.wdata[i]) begin
          @(negedge vif.clk);
          // flush 公告在 APB access 拍产生；停在 negedge 上再驱动，第一个 beat 就落在 flush 拍
          if (t.align_flush && i == 0) while (model.flush_seq == t.flush_seen) @(negedge vif.clk);
          vif.wdata  <= t.wdata[i];
          vif.wstrb  <= t.wstrb[i];
          vif.wlast  <= (i == t.wdata.size() - 1);
          vif.wvalid <= 1'b1;
          do @(posedge vif.clk); while (!vif.wready);
        end
        @(negedge vif.clk);
        vif.wvalid <= 1'b0;
        vif.wlast  <= 1'b0;
      end
    endtask

    task ar_thread();
      refsub_axi_txn t;
      bit            have;
      have = 1'b0;
      forever begin
        if (!have) ar_q.get(t);
        @(negedge vif.clk);
        vif.arid    <= t.id;
        vif.araddr  <= t.addr;
        vif.arlen   <= t.len;
        vif.arsize  <= t.size;
        vif.arburst <= t.burst;
        vif.arvalid <= 1'b1;
        do @(posedge vif.clk); while (!vif.arready);
        exp_ap.write(t);   // 期望顺序 = AR 接受顺序，同 ID 保序
        if (t.align_flush) begin
          // 用 rready 把第一个读 beat 压到 flush 拍；只在串行 case 用，并发 case 不做 flush
          // 等 flush 期间 arvalid 必须先撤，否则 DUT 会把同一笔 AR 重复接受
          vif.rready <= 1'b0;
          @(negedge vif.clk);
          vif.arvalid <= 1'b0;
          while (model.flush_seq == t.flush_seen) @(negedge vif.clk);
          vif.rready <= 1'b1;
          have = ar_q.try_get(t);
        end else begin
          // 队列里还有事务就下一拍接着发，否则撤 arvalid
          have = ar_q.try_get(t);
          if (!have) begin
            @(negedge vif.clk);
            vif.arvalid <= 1'b0;
          end
        end
      end
    endtask
  endclass

  class refsub_axi_monitor extends dvstack_monitor_base #(refsub_axi_txn);
    `uvm_component_utils(refsub_axi_monitor)
    localparam int NID = 4;
    virtual refsub_axi_if vif;
    mailbox #(refsub_axi_txn) done_q;      // 采样线程 → observe()
    refsub_axi_txn wr_q[$];                // 已接受 AW、尚未收到 B 的写事务（全局 AW 顺序）
    refsub_axi_txn rd_q[NID][$];           // 已接受 AR、尚未收齐 R 的读事务（per-ID）
    int unsigned   acc  = 0;
    int unsigned   n_wr = 0;
    int unsigned   n_rd = 0;
    bit            started = 1'b0;

    function new(string name = "axi_mon", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_extra();
      done_q = new();
    endfunction

    // 首次调用起逐拍采样线程，之后每取到一个完整事务就返回
    virtual task observe(output refsub_axi_txn t);
      if (!started) begin
        started = 1'b1;
        fork
          sample_thread();
        join_none
      end
      done_q.get(t);
    endtask

    // 逐拍处理五个通道：W beat 归属写队首事务，B 弹出写队首；
    // R beat 归属该 rid 的读队首事务，rlast 收齐后弹出。
    task sample_thread();
      refsub_axi_txn t;
      forever begin
        @(posedge vif.clk);
        if (vif.awvalid && vif.awready) begin
          t = refsub_axi_txn::type_id::create("t");
          t.write   = 1'b1;
          t.id      = vif.awid;
          t.addr    = vif.awaddr;
          t.len     = vif.awlen;
          t.size    = vif.awsize;
          t.burst   = vif.awburst;
          t.t_req   = $realtime;
          t.acc_idx = acc++;
          wr_q.push_back(t);
          n_wr++;
        end
        if (vif.wvalid && vif.wready) begin
          if (wr_q.size() == 0) begin
            `uvm_error("REFSUB", "W beat without an accepted AW")
          end else begin
            t = wr_q[0];
            t.wdata.push_back(vif.wdata);
            t.wstrb.push_back(vif.wstrb);
            t.t_w.push_back($realtime);
            t.w_full.push_back(vif.fifo_full);
            t.w_flush.push_back(vif.flush);
          end
        end
        if (vif.bvalid && vif.bready) begin
          if (wr_q.size() == 0) begin
            `uvm_error("REFSUB", "B response without an accepted AW")
          end else begin
            t = wr_q.pop_front();
            t.bid   = vif.bid;
            t.bresp = vif.bresp;
            t.t_b   = $realtime;
            t.outstanding = n_wr + n_rd;
            n_wr--;
            done_q.put(t);
          end
        end
        if (vif.arvalid && vif.arready) begin
          t = refsub_axi_txn::type_id::create("t");
          t.write   = 1'b0;
          t.id      = vif.arid;
          t.addr    = vif.araddr;
          t.len     = vif.arlen;
          t.size    = vif.arsize;
          t.burst   = vif.arburst;
          t.t_req   = $realtime;
          t.acc_idx = acc++;
          rd_q[t.id].push_back(t);
          n_rd++;
        end
        if (vif.rvalid && vif.rready) begin
          if (rd_q[vif.rid].size() == 0) begin
            `uvm_error("REFSUB", $sformatf("R beat for id %0d without a pending AR (n_rd=%0d q=%0d/%0d/%0d/%0d acc=%0d)",
                                           vif.rid, n_rd, rd_q[0].size(), rd_q[1].size(),
                                           rd_q[2].size(), rd_q[3].size(), acc))
          end else begin
            t = rd_q[vif.rid][0];
            t.rid = vif.rid;
            t.rdata.push_back(vif.rdata);
            t.rresp.push_back(vif.rresp);
            t.rlast.push_back(vif.rlast);
            t.t_r.push_back($realtime);
            t.r_empty.push_back(vif.fifo_empty);
            t.r_flush.push_back(vif.flush);
            if (vif.rlast) begin
              t.outstanding = n_wr + n_rd;
              t.ooo        = earlier_pending(t);
              rd_q[vif.rid].pop_front();
              n_rd--;
              done_q.put(t);
            end
          end
        end
      end
    endtask

    // 跨 ID 乱序：本事务完成时还有更早接受却仍在途的其他 ID 读事务
    function bit earlier_pending(refsub_axi_txn t);
      for (int k = 0; k < NID; k++) begin
        if (k == int'(t.id)) continue;
        foreach (rd_q[k][i]) if (rd_q[k][i].acc_idx < t.acc_idx) return 1'b1;
      end
      return 1'b0;
    endfunction
  endclass

  class refsub_axi_agent extends dvstack_agent_base #(refsub_axi_txn, refsub_axi_txn);
    `uvm_component_utils(refsub_axi_agent)
    virtual refsub_axi_if vif;
    refsub_model model;
    function new(string name = "axi_agt", uvm_component parent = null);
      super.new(name, parent);
    endfunction
    virtual function dvstack_monitor_base #(refsub_axi_txn) create_monitor();
      refsub_axi_monitor m = refsub_axi_monitor::type_id::create("axi_mon", this);
      m.vif = vif;
      return m;
    endfunction
    virtual function dvstack_driver_base #(refsub_axi_txn, refsub_axi_txn) create_driver();
      refsub_axi_driver d = refsub_axi_driver::type_id::create("axi_drv", this);
      d.vif   = vif;
      d.model = model;
      return d;
    endfunction
  endclass

  // 并发 scoreboard：exp 按 AW / AR 接受顺序入队，act 按完成顺序到达。
  // 写侧按 AW 顺序配对（B 顺序 = AW 顺序），读侧按 rid 配对（同 ID 保序），跨 ID 乱序不会配错。
  // 基类的 exp_q 只用来让 report_phase 统计"发出但没完成"的事务。
  `uvm_analysis_imp_decl(_axi_exp)
  `uvm_analysis_imp_decl(_axi_act)

  class refsub_axi_scoreboard extends dvstack_scoreboard_base #(refsub_axi_txn);
    `uvm_component_utils(refsub_axi_scoreboard)
    localparam int NID = 4;
    typedef uvm_analysis_imp_axi_exp #(refsub_axi_txn, refsub_axi_scoreboard) axi_exp_imp_t;
    typedef uvm_analysis_imp_axi_act #(refsub_axi_txn, refsub_axi_scoreboard) axi_act_imp_t;
    axi_exp_imp_t axi_exp_imp;
    axi_act_imp_t axi_act_imp;
    refsub_model  model;
    mailbox #(refsub_axi_txn) done_mbx;
    refsub_axi_txn exp_wr_q[$];
    refsub_axi_txn exp_rd_q[NID][$];

    function new(string name = "axi_sb", uvm_component parent = null);
      super.new(name, parent);
      axi_exp_imp = new("axi_exp_imp", this);
      axi_act_imp = new("axi_act_imp", this);
    endfunction

    function void write_axi_exp(refsub_axi_txn t);
      if (t.write) exp_wr_q.push_back(t);
      else         exp_rd_q[t.id].push_back(t);
      exp_q.push_back(t);
    endfunction

    function void write_axi_act(refsub_axi_txn t);
      refsub_axi_txn e;
      if (t.write) begin
        if (exp_wr_q.size() == 0) begin
          no_exp(t);
          return;
        end
        e = exp_wr_q.pop_front();
      end else begin
        if (exp_rd_q[t.rid].size() == 0) begin
          no_exp(t);
          return;
        end
        e = exp_rd_q[t.rid].pop_front();
      end
      drop_exp(e);
      dvstack_metrics::inc_compared();
      if (compare(e, t)) begin
        n_matched++;
      end else begin
        dvstack_metrics::inc_mismatch("MISMATCH");
        `uvm_error("DVSTACK", $sformatf("mismatch\n  expected: %s\n  actual:   %s", item_str(e), item_str(t)))
      end
      // 比对完再投完成记录，序列等到它时模型与比对都已推进
      if (done_mbx != null) done_mbx.try_put(t);
    endfunction

    function void no_exp(refsub_axi_txn t);
      dvstack_metrics::inc_mismatch("NO_EXP");
      `uvm_error("DVSTACK", $sformatf("actual transaction without expected entry: %s", item_str(t)))
      if (done_mbx != null) done_mbx.try_put(t);
    endfunction

    function void drop_exp(refsub_axi_txn e);
      foreach (exp_q[i]) begin
        if (exp_q[i] == e) begin
          exp_q.delete(i);
          return;
        end
      end
    endfunction

    // 期望值全部由影子模型按拍推算：非法参数 / 部分 wstrb / 满 / 空 / flush 拍都不入队或出队
    virtual function bit compare(refsub_axi_txn expected, refsub_axi_txn actual);
      bit        ok = 1'b1;
      bit        legal;
      bit        exp_err;
      bit [31:0] d;
      if ((expected.write != actual.write) || (expected.id != actual.id) ||
          (expected.addr != actual.addr) || (expected.len != actual.len) ||
          (expected.size != actual.size) || (expected.burst != actual.burst)) return 1'b0;
      model.advance(actual.t_req);
      legal   = model.legal(actual.addr, actual.len, actual.size, actual.burst);
      exp_err = !legal;
      if (actual.write) begin
        if (actual.wdata.size() != expected.wdata.size()) return 1'b0;
        foreach (expected.wdata[i]) begin
          if ((actual.wdata[i] != expected.wdata[i]) || (actual.wstrb[i] != expected.wstrb[i])) ok = 1'b0;
          model.advance(actual.t_w[i]);
          if (legal && !((&actual.wstrb[i]) && !model.in_flush(actual.t_w[i]) &&
                         model.fifo_push(actual.wdata[i]))) exp_err = 1'b1;
        end
        if (actual.bid != expected.id) ok = 1'b0;
        if (actual.bresp != (exp_err ? 2'b10 : 2'b00)) ok = 1'b0;
      end else begin
        if (actual.rdata.size() != int'(actual.len) + 1) return 1'b0;
        foreach (actual.rdata[i]) begin
          model.advance(actual.t_r[i]);
          if (legal && !model.in_flush(actual.t_r[i]) && model.fifo_pop(d)) begin
            if ((actual.rdata[i] != d) || (actual.rresp[i] != 2'b00)) ok = 1'b0;
          end else begin
            if ((actual.rdata[i] != 32'h0) || (actual.rresp[i] != 2'b10)) ok = 1'b0;
          end
          if (actual.rlast[i] != (i == int'(actual.len))) ok = 1'b0;
        end
        if (actual.rid != expected.id) ok = 1'b0;
      end
      return ok;
    endfunction

    virtual function string item_str(refsub_axi_txn t);
      return t.convert2string();
    endfunction
  endclass

  class refsub_axi_coverage extends dvstack_coverage_base #(refsub_axi_txn);
    // 满 / 空 / flush 探针由 monitor 逐拍采样后聚合；读事务没有 strobe，按全 1 计入
    covergroup cg_refsub_tp02_01 with function sample(bit [7:0] len, bit [1:0] resp, bit [3:0] strb,
                                                      bit full, bit empty, bit flush);
      option.per_instance = 1;
      cp_len:   coverpoint len   { bins single = {8'd0}; bins burst = {[8'd1:8'd8]}; bins illegal = default; }
      cp_resp:  coverpoint resp  { bins okay = {2'b00}; bins slverr = {2'b10}; }
      cp_strb:  coverpoint strb  { bins full = {4'hF}; bins partial = default; }
      cp_full:  coverpoint full  { bins hit = {1'b1}; }
      cp_empty: coverpoint empty { bins hit = {1'b1}; }
      cp_flush: coverpoint flush { bins hit = {1'b1}; }
    endgroup
    // 并发覆盖：ID 分布、outstanding > 1、跨 ID 乱序完成、单拍与突发并存
    covergroup cg_refsub_tp02_03 with function sample(bit [1:0] id, int unsigned outstanding,
                                                      bit ooo, bit [7:0] len);
      option.per_instance = 1;
      cp_id:          coverpoint id { bins id0 = {2'd0}; bins id1 = {2'd1};
                                       bins id2 = {2'd2}; bins id3 = {2'd3}; }
      cp_outstanding: coverpoint outstanding { bins multi = {[2:8]}; }
      cp_ooo:         coverpoint ooo { bins hit = {1'b1}; }
      cp_burst:       coverpoint len { bins single = {8'd0}; bins burst = {[8'd1:8'd8]}; }
    endgroup
    `uvm_component_utils(refsub_axi_coverage)
    function new(string name = "axi_cov", uvm_component parent = null);
      super.new(name, parent);
      cg_refsub_tp02_01 = new();
      cg_refsub_tp02_03 = new();
    endfunction
    virtual function void sample(refsub_axi_txn t);
      bit       full = 1'b0;
      bit       empty = 1'b0;
      bit       flush = 1'b0;
      bit [1:0] resp;
      bit [3:0] strb = 4'hF;
      if (t.write) begin
        foreach (t.w_full[i]) begin
          if (t.w_full[i]) full = 1'b1;
          if (t.w_flush[i]) flush = 1'b1;
        end
        // 任一拍是部分 strobe 就按部分采样，否则整笔事务都会被记成全 1
        foreach (t.wstrb[i]) if (t.wstrb[i] != 4'hF) strb = t.wstrb[i];
        resp = t.bresp;
      end else begin
        foreach (t.r_empty[i]) begin
          if (t.r_empty[i]) empty = 1'b1;
          if (t.r_flush[i]) flush = 1'b1;
        end
        resp = (t.rresp.size() != 0) ? t.rresp[0] : 2'b00;
      end
      cg_refsub_tp02_01.sample(t.len, resp, strb, full, empty, flush);
      cg_refsub_tp02_03.sample(t.id, t.outstanding, t.ooo, t.len);
    endfunction
  endclass

  // ---------------- env ----------------
  class refsub_env extends dvstack_base_env;
    `uvm_component_utils(refsub_env)
    refsub_apb_agent      apb_agt;
    refsub_ral            ral;
    refsub_apb_scoreboard apb_sb;
    refsub_apb_coverage   apb_cov;
    refsub_c_bridge       cbridge;
    refsub_axi_agent      axi_agt;
    refsub_axi_scoreboard axi_sb;
    refsub_axi_coverage   axi_cov;
    refsub_model          model;
    virtual refsub_apb_if apb_vif;                // 由 test 在创建后直接赋值
    virtual refsub_axi_if axi_vif;
    virtual dvstack_clk_rst_if cr_vif;
    int unsigned fifo_depth = 8;
    int unsigned max_len    = 8;
    int unsigned id_width   = 2;
    int unsigned max_out    = 4;

    function new(string name = "env", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void create_components();
      refsub_cfg dcfg;
      // 参数真值由 top 经 config_db 下发，模型按同一组值建模
      void'(uvm_config_db #(int)::get(null, "uvm_test_top", "fifo_depth", fifo_depth));
      void'(uvm_config_db #(int)::get(null, "uvm_test_top", "max_len", max_len));
      void'(uvm_config_db #(int)::get(null, "uvm_test_top", "id_width", id_width));
      void'(uvm_config_db #(int)::get(null, "uvm_test_top", "max_out", max_out));
      if (!$cast(dcfg, cfg)) `uvm_fatal("REFSUB", "cfg is not refsub_cfg");
      model = new(fifo_depth, max_len);
      model.clk_ns = cr_vif.clk_ns;
      apb_agt = refsub_apb_agent::type_id::create("apb_agt", this);
      apb_agt.vif   = apb_vif;
      apb_agt.model = model;
      if (cfg.is_active) begin
        ral = refsub_ral::type_id::create("ral", this);
        ral.apb_agt = apb_agt;
      end
      apb_sb  = refsub_apb_scoreboard::type_id::create("apb_sb", this);
      apb_sb.model = model;
      apb_cov = refsub_apb_coverage::type_id::create("apb_cov", this);
      cbridge = refsub_c_bridge::type_id::create("cbridge", this);
      cbridge.vif    = apb_vif;
      cbridge.cr_vif = cr_vif;
      cbridge.sb     = apb_sb;
      cbridge.cfg    = cfg;
      axi_agt = refsub_axi_agent::type_id::create("axi_agt", this);
      axi_agt.vif   = axi_vif;
      axi_agt.model = model;
      axi_sb  = refsub_axi_scoreboard::type_id::create("axi_sb", this);
      axi_sb.model    = model;
      axi_sb.done_mbx = dcfg.done_mbx;
      axi_cov = refsub_axi_coverage::type_id::create("axi_cov", this);
    endfunction

    virtual function void connect_extra();
      refsub_apb_driver apb_drv;
      refsub_axi_driver axi_drv;
      if (cfg.is_active) begin
        if (!$cast(apb_drv, apb_agt.drv)) `uvm_fatal("REFSUB", "apb_agt.drv is not refsub_apb_driver")
        apb_drv.exp_ap.connect(apb_sb.exp_imp);
        if (!$cast(axi_drv, axi_agt.drv)) `uvm_fatal("REFSUB", "axi_agt.drv is not refsub_axi_driver")
        axi_drv.exp_ap.connect(axi_sb.axi_exp_imp);
      end
      apb_agt.mon.ap.connect(apb_sb.act_imp);
      apb_agt.mon.ap.connect(apb_cov.analysis_export);
      axi_agt.mon.ap.connect(axi_sb.axi_act_imp);
      axi_agt.mon.ap.connect(axi_cov.analysis_export);
    endfunction
  endclass

  // ---------------- 序列 ----------------
  // item 序列：在 APB agent sequencer 上产生 n 个访问；pick() 决定取值方式
  class refsub_apb_item_sequence extends uvm_sequence #(refsub_apb_txn);
    `uvm_object_utils(refsub_apb_item_sequence)
    int unsigned n = 8;
    function new(string name = "refsub_apb_item_sequence");
      super.new(name);
    endfunction
    virtual function void pick(refsub_apb_txn t);
      // 0x00..0x10 覆盖五个寄存器与未对齐/未映射地址，0x11 以上保证 unmapped bin
      if (!t.randomize() with { t.addr dist { [8'h00:8'h10] := 70, [8'h11:8'hFF] := 30 }; })
        `uvm_fatal("REFSUB", "randomize failed")
    endfunction
    task body();
      refsub_apb_txn t;
      repeat (n) begin
        t = refsub_apb_txn::type_id::create("t");
        start_item(t);
        pick(t);
        finish_item(t);
      end
    endtask
  endclass

  // 定向 item 序列：pick() 从 q 顺序取值
  class refsub_apb_fixed_item_sequence extends refsub_apb_item_sequence;
    `uvm_object_utils(refsub_apb_fixed_item_sequence)
    refsub_apb_op_t q[$];
    int unsigned idx = 0;
    function new(string name = "refsub_apb_fixed_item_sequence");
      super.new(name);
    endfunction
    virtual function void pick(refsub_apb_txn t);
      t.write = q[idx].write;
      t.addr  = q[idx].addr;
      t.data  = q[idx].data;
      idx++;
    endfunction
  endclass

  // AXI item 序列：事务已在 vseq 里构造好，这里只按顺序发出去。
  // driver 入队即返回，完成要靠 scoreboard 投回 cfg.done_mbx 的记录来等：
  // wait_each = 1 逐笔等（串行 case，事务之间严格不重叠），否则一次发完再等全部（并发 case）。
  class refsub_axi_fixed_item_sequence extends uvm_sequence #(refsub_axi_txn);
    `uvm_object_utils(refsub_axi_fixed_item_sequence)
    refsub_axi_txn q[$];
    mailbox #(refsub_axi_txn) done_mbx;
    virtual dvstack_clk_rst_if cr_vif;
    bit          wait_each      = 1'b1;
    int unsigned timeout_cycles = 20000;
    function new(string name = "refsub_axi_fixed_item_sequence");
      super.new(name);
    endfunction
    task body();
      foreach (q[i]) begin
        start_item(q[i]);
        finish_item(q[i]);
        if (wait_each) wait_done(1);
      end
      if (!wait_each) wait_done(q.size());
    endtask
    task wait_done(int unsigned n);
      int unsigned got  = 0;
      int unsigned idle = 0;
      refsub_axi_txn d;
      while (got < n) begin
        if (done_mbx.num() > 0) begin
          done_mbx.get(d);
          got++;
          idle = 0;
        end else begin
          @(posedge cr_vif.clk);
          idle++;
          if (idle >= timeout_cycles) begin
            `uvm_error("REFSUB", $sformatf("timeout: %0d of %0d AXI transaction(s) never completed",
                                           n - got, n))
            return;
          end
        end
      end
    endtask
  endclass

  // 虚拟序列里的一步：一次 APB 访问或一个 AXI 事务，按登记顺序串行执行
  class refsub_step;
    bit             is_axi;
    refsub_apb_op_t apb;
    refsub_axi_txn  axi;
    function new(bit is_axi = 1'b0);
      this.is_axi = is_axi;
    endfunction
  endclass

  // 虚拟序列：经 env.vseqr 启动，item 序列再起在 agent sequencer 上。
  // steps 按登记顺序串行跑；start_delay 让并发场景里的另一条 vseq 晚几拍起跑。
  class refsub_vseq extends dvstack_base_sequence;
    `uvm_object_utils(refsub_vseq)
    refsub_step  steps[$];
    bit          random_apb  = 1'b0;   // steps 为空时是否跑随机 APB 序列
    int unsigned start_delay = 0;

    function new(string name = "refsub_vseq");
      super.new(name);
    endfunction

    function void add_apb_op(bit write, bit [7:0] addr, bit [31:0] data);
      refsub_step s = new(1'b0);
      s.apb.write = write;
      s.apb.addr  = addr;
      s.apb.data  = data;
      steps.push_back(s);
    endfunction

    // 登记一个 AXI 事务并返回句柄，beat 用 add_beat 逐拍填
    function refsub_axi_txn begin_axi(bit write, bit [1:0] id, bit [7:0] addr, bit [7:0] len);
      refsub_step s = new(1'b1);
      s.axi       = refsub_axi_txn::type_id::create("t");
      s.axi.write = write;
      s.axi.id    = id;
      s.axi.addr  = addr;
      s.axi.len   = len;
      s.axi.size  = 3'd2;
      s.axi.burst = 2'b01;
      steps.push_back(s);
      return s.axi;
    endfunction

    // 读事务没有 beat，不需要句柄；需要改 size / burst / align_flush 时用 begin_axi
    function void add_axi_read(bit [1:0] id, bit [7:0] addr, bit [7:0] len);
      void'(begin_axi(1'b0, id, addr, len));
    endfunction

    function void add_beat(refsub_axi_txn t, bit [31:0] data, bit [3:0] strb);
      t.wdata.push_back(data);
      t.wstrb.push_back(strb);
    endfunction

    // 并发批量：一次把整批事务交给 driver（driver 内按通道排队，可多个同时在途），等全部完成
    task run_axi_batch(refsub_axi_txn txns[$]);
      refsub_env denv;
      refsub_cfg dcfg;
      refsub_axi_fixed_item_sequence fs;
      if (!$cast(denv, env)) `uvm_fatal("REFSUB", "env is not refsub_env")
      if (!$cast(dcfg, cfg)) `uvm_fatal("REFSUB", "cfg is not refsub_cfg")
      fs = refsub_axi_fixed_item_sequence::type_id::create("axi_iseq_batch");
      fs.q         = txns;
      fs.done_mbx  = dcfg.done_mbx;
      fs.cr_vif    = denv.cr_vif;
      fs.wait_each = 1'b0;
      fs.start(denv.axi_agt.sqr);
    endtask

    task body();
      refsub_env denv;
      refsub_cfg dcfg;
      if (!$cast(denv, env)) `uvm_fatal("REFSUB", "env is not refsub_env")
      if (!$cast(dcfg, cfg)) `uvm_fatal("REFSUB", "cfg is not refsub_cfg")
      repeat (start_delay) @(posedge denv.cr_vif.clk);
      foreach (steps[i]) begin
        if (steps[i].is_axi) begin
          refsub_axi_fixed_item_sequence fs =
              refsub_axi_fixed_item_sequence::type_id::create("axi_iseq_fixed");
          fs.q.push_back(steps[i].axi);
          fs.done_mbx = dcfg.done_mbx;
          fs.cr_vif   = denv.cr_vif;
          fs.start(denv.axi_agt.sqr);
        end else begin
          refsub_apb_fixed_item_sequence fs =
              refsub_apb_fixed_item_sequence::type_id::create("apb_iseq_fixed");
          fs.q.push_back(steps[i].apb);
          fs.n = 1;
          fs.start(denv.apb_agt.sqr);
        end
      end
      if (random_apb) begin
        refsub_apb_item_sequence iseq = refsub_apb_item_sequence::type_id::create("apb_iseq");
        iseq.n = dcfg.n_items;
        iseq.start(denv.apb_agt.sqr);
      end
    endtask
  endclass

  // 并发虚拟序列：分阶段安全流量——写满 → 并发读空 → 补写 → 并发读回。
  // 并发阶段只用合法参数、不碰满 / 空 / flush，所以 scoreboard 能按完成顺序严格比对。
  class refsub_conc_vseq extends refsub_vseq;
    `uvm_object_utils(refsub_conc_vseq)
    int unsigned depth   = 8;
    int unsigned max_len = 8;
    int unsigned n_txn   = 4;   // 每个阶段的并发事务数（≤ MAX_OUT）
    refsub_axi_txn batch[$];   // gen_batch 生成的事务，run_axi_batch 一次发出去

    function new(string name = "refsub_conc_vseq");
      super.new(name);
    endfunction

    // 生成一批事务放进 batch，返回实际总 beat 数（≤ budget）。
    // 第一笔固定单拍、其余随机；ID 用洗牌排列，既覆盖全部 ID 又让 AR 顺序与轮询顺序错开。
    function int unsigned gen_batch(input bit write, input int unsigned budget);
      int unsigned len_q[$];
      int unsigned ids[4];
      int unsigned n;
      int unsigned left;
      n = (n_txn > budget) ? budget : n_txn;
      batch.delete();
      for (int k = 0; k < 4; k++) ids[k] = k;
      for (int k = 3; k > 0; k--) begin
        int unsigned j   = $urandom_range(k);
        int unsigned tmp = ids[k];
        ids[k] = ids[j];
        ids[j] = tmp;
      end
      left = budget;
      for (int k = 0; k < n; k++) begin
        int unsigned rest = n - k - 1;
        int unsigned room = (left > rest + 1) ? (left - 1 - rest) : 0;
        // 末笔固定单拍：保证 cp_burst.single 命中，且前几笔够长才有在途重叠
        int unsigned ub   = (k == n - 1 || room == 0) ? 0 : ((room > max_len) ? max_len : room);
        int unsigned l    = (ub == 0) ? 0 : $urandom_range(ub);
        len_q.push_back(l);
        left -= (l + 1);
      end
      // 没用完的 beat 补到还有余量的事务上，让总 beat 数尽量等于 budget
      for (int k = n - 2; k >= 0 && left > 0; k--) begin
        int unsigned room = (max_len > len_q[k]) ? (max_len - len_q[k]) : 0;
        int unsigned add  = (left > room) ? room : left;
        len_q[k] += add;
        left    -= add;
      end
      for (int k = 0; k < n; k++) begin
        refsub_axi_txn t = refsub_axi_txn::type_id::create("t");
        t.write = write;
        t.id    = 2'(ids[k % 4]);
        t.addr  = 8'($urandom_range(3) << 2);
        t.len   = 8'(len_q[k]);
        t.size  = 3'd2;
        t.burst = 2'b01;
        if (write) begin
          for (int i = 0; i <= len_q[k]; i++) begin
            t.wdata.push_back($urandom);
            t.wstrb.push_back(4'hF);
          end
        end
        batch.push_back(t);
      end
      return budget - left;
    endfunction

    task body();
      refsub_env denv;
      refsub_cfg dcfg;
      refsub_axi_txn wr[$];
      refsub_axi_txn rd[$];
      int unsigned wrote;
      int unsigned read_back;
      int unsigned budget;
      if (!$cast(denv, env)) `uvm_fatal("REFSUB", "env is not refsub_env")
      if (!$cast(dcfg, cfg)) `uvm_fatal("REFSUB", "cfg is not refsub_cfg")
      depth   = denv.fifo_depth;
      max_len = denv.max_len;
      n_txn   = (dcfg.n_out > denv.max_out) ? denv.max_out : dcfg.n_out;
      repeat (start_delay) @(posedge denv.cr_vif.clk);

      wrote = gen_batch(1'b1, depth);
      run_axi_batch(batch);
      read_back = gen_batch(1'b0, wrote);
      run_axi_batch(batch);

      budget = depth - (wrote - read_back);
      if (budget > depth / 2) budget = depth / 2;
      wrote = gen_batch(1'b1, budget);
      run_axi_batch(batch);
      read_back = gen_batch(1'b0, wrote);
      run_axi_batch(batch);

      add_apb_op(1'b0, 8'h08, 32'h0);
      super.body();
    endtask
  endclass
endpackage
