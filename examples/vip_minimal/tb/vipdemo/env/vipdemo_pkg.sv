// vipdemo 环境：APB3 与 AXI4 三个 VIP agent + 适配器 + scoreboard；全部继承 dvstack 骨架，只实现 hook。
// VIP 只依赖 uvm_pkg，tb 侧经 dvstack_vip_adapter 把 VIP 事务转成这里的 vipdemo_*_txn 再进 scoreboard。
package vipdemo_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  import dvstack_pkg::*;
  import dvstack_vip_apb_pkg::*;
  import dvstack_vip_axi_pkg::*;

  // ---------------- dv 侧事务 ----------------
  class vipdemo_apb_txn extends uvm_sequence_item;
    bit        write;
    bit [31:0] addr;
    bit [31:0] data;    // 写入值
    bit [31:0] rdata;   // 实际读回
    bit        slverr;
    `uvm_object_utils(vipdemo_apb_txn)

    function new(string name = "vipdemo_apb_txn");
      super.new(name);
    endfunction

    function string convert2string();
      return $sformatf("write=%0b addr=0x%02h data=0x%08h rdata=0x%08h slverr=%0b",
                       write, addr, data, rdata, slverr);
    endfunction
  endclass

  // 一笔 AXI 事务；写事务 data 是 W 拍数据，读事务 data 是读回数据
  class vipdemo_axi_txn extends uvm_sequence_item;
    bit          write;
    bit [3:0]    id;
    bit [31:0]   addr;
    bit [7:0]    len;
    bit [31:0]   data[$];
    bit [3:0]    strb[$];
    bit [1:0]    resp;
    bit [1:0]    exp_resp = 2'b00;   // 期望响应，默认为 OKAY
    `uvm_object_utils(vipdemo_axi_txn)

    function new(string name = "vipdemo_axi_txn");
      super.new(name);
    endfunction

    function string convert2string();
      string s;
      s = $sformatf("%s id=%0d addr=0x%08h len=%0d resp=%0d", write ? "WR" : "RD", id, addr, len, resp);
      foreach (data[i]) s = {s, $sformatf(" d[%0d]=0x%08h", i, data[i])};
      return s;
    endfunction
  endclass

  // ---------------- VIP 适配器 ----------------
  class vipdemo_apb_adapter extends dvstack_vip_adapter #(apb_txn, vipdemo_apb_txn);
    `uvm_component_utils(vipdemo_apb_adapter)

    function new(string name = "vipdemo_apb_adapter", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function vipdemo_apb_txn convert(apb_txn v);
      vipdemo_apb_txn d = vipdemo_apb_txn::type_id::create("d");
      d.write  = v.write;
      d.addr   = v.addr;
      d.data   = v.wdata;
      d.rdata  = v.rdata;
      d.slverr = v.slverr;
      return d;
    endfunction
  endclass

  class vipdemo_axi_adapter extends dvstack_vip_adapter #(axi_txn, vipdemo_axi_txn);
    `uvm_component_utils(vipdemo_axi_adapter)

    function new(string name = "vipdemo_axi_adapter", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function vipdemo_axi_txn convert(axi_txn v);
      vipdemo_axi_txn d = vipdemo_axi_txn::type_id::create("d");
      d.write = v.is_write;
      d.id    = v.id;
      d.addr  = v.addr;
      d.len   = v.len;
      d.resp  = v.resp;
      foreach (v.data[i]) d.data.push_back(v.data[i]);
      foreach (v.strb[i]) d.strb.push_back(v.strb[i]);
      return d;
    endfunction
  endclass

  // ---------------- APB 寄存器影子模型 ----------------
  // 语义照 design/README.md：未对齐、越界与只读寄存器写回 PSLVERR
  class vipdemo_reg_model;
    bit [31:0] scratch = '0;
    bit [31:0] src     = '0;
    bit [31:0] dst     = '0;
    bit [31:0] len     = '0;

    function void write(bit [31:0] addr, bit [31:0] data, output bit slverr);
      bit [7:0] a = addr[7:0];
      slverr = 1'b1;
      if (a[1:0] != 2'b00 || a > 8'h18) return;
      case (a)
        8'h00, 8'h18: return;   // 只读
        8'h04: scratch = data;
        8'h08: src     = data;
        8'h0C: dst     = data;
        8'h10: len     = data;
        8'h14: ;                // start 自清
        default: ;
      endcase
      slverr = 1'b0;
    endfunction

    function void read(bit [31:0] addr, output bit [31:0] data, output bit slverr);
      bit [7:0] a = addr[7:0];
      data   = '0;
      slverr = 1'b1;
      if (a[1:0] != 2'b00 || a > 8'h18) return;
      slverr = 1'b0;
      case (a)
        8'h00: data = 32'h5649_5044;
        8'h04: data = scratch;
        8'h08: data = src;
        8'h0C: data = dst;
        8'h10: data = len;
        default: data = '0;
      endcase
    endfunction
  endclass

  // ---------------- scoreboard ----------------
  class vipdemo_apb_sb extends dvstack_scoreboard_base #(vipdemo_apb_txn);
    `uvm_component_utils(vipdemo_apb_sb)
    vipdemo_reg_model model;

    function new(string name = "apb_sb", uvm_component parent = null);
      super.new(name, parent);
      model = new();
    endfunction

    virtual function bit compare(vipdemo_apb_txn expected, vipdemo_apb_txn actual);
      bit        exp_err;
      bit [31:0] exp_rdata;
      if ((expected.write != actual.write) || (expected.addr != actual.addr)) return 1'b0;
      if (actual.write) begin
        model.write(actual.addr, actual.data, exp_err);
        return (actual.data == expected.data) && (actual.slverr == exp_err);
      end
      model.read(actual.addr, exp_rdata, exp_err);
      // STATUS 的 busy/done 由 copy engine 的实时状态决定，轮询读只检查错误标志
      if (actual.addr[7:0] == 8'h18) return (actual.slverr == exp_err);
      return (actual.rdata == exp_rdata) && (actual.slverr == exp_err);
    endfunction

    virtual function string item_str(vipdemo_apb_txn t);
      return t.convert2string();
    endfunction
  endclass

  // DUT 内部 RAM 的影子模型：写事务按 strobe 更新，读事务逐拍比对
  class vipdemo_axi_sb extends dvstack_scoreboard_base #(vipdemo_axi_txn);
    `uvm_component_utils(vipdemo_axi_sb)
    bit [31:0] mem[4096];

    function new(string name = "axi_sb", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function bit compare(vipdemo_axi_txn expected, vipdemo_axi_txn actual);
      bit        ok = 1'b1;
      bit [31:0] ba;
      bit [31:0] d;
      bit [3:0]  s;
      if ((expected.write != actual.write) || (expected.id != actual.id) ||
          (expected.addr != actual.addr) || (expected.len != actual.len)) return 1'b0;
      if (actual.data.size() != int'(actual.len) + 1) return 1'b0;
      if (actual.resp != expected.exp_resp) return 1'b0;
      for (int i = 0; i < actual.data.size(); i++) begin
        ba = actual.addr + (i * 4);
        d  = actual.data[i];
        if (actual.write && ((i >= expected.data.size()) || (d != expected.data[i]))) ok = 1'b0;
        // 越界访问由 DUT 回 SLVERR 且不改内存，影子模型同样不碰
        if (ba < 32'h0000_4000) begin
          if (actual.write) begin
            s = (i < actual.strb.size()) ? actual.strb[i] : 4'hF;
            for (int b = 0; b < 4; b++) if (s[b]) mem[ba[13:2]][b*8 +: 8] = d[b*8 +: 8];
          end else if (d != mem[ba[13:2]]) begin
            ok = 1'b0;
          end
        end
      end
      return ok;
    endfunction

    virtual function string item_str(vipdemo_axi_txn t);
      return t.convert2string();
    endfunction
  endclass

  // copy engine 走 VIP slave 内存：读出与写回的每一拍都必须是预置图样
  class vipdemo_copy_sb extends dvstack_scoreboard_base #(vipdemo_axi_txn);
    `uvm_component_utils(vipdemo_copy_sb)
    bit [31:0] first = 32'hA000_0000;

    function new(string name = "copy_sb", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function bit compare(vipdemo_axi_txn expected, vipdemo_axi_txn actual);
      bit ok = 1'b1;
      if ((expected.write != actual.write) || (expected.addr != actual.addr) ||
          (expected.len != actual.len)) return 1'b0;
      if (actual.data.size() != int'(actual.len) + 1) return 1'b0;
      if (actual.resp != 2'b00) return 1'b0;
      for (int i = 0; i < actual.data.size(); i++)
        if (actual.data[i] != first + i) ok = 1'b0;
      return ok;
    endfunction

    virtual function string item_str(vipdemo_axi_txn t);
      return t.convert2string();
    endfunction
  endclass

  // ---------------- cfg ----------------
  class vipdemo_cfg extends dvstack_cfg_base;
    int unsigned max_out = 2;
    int unsigned n_words = 8;
    `uvm_object_utils(vipdemo_cfg)

    function new(string name = "vipdemo_cfg");
      super.new(name);
    endfunction

    virtual function void apply_cfg();
      void'(dvstack_plusargs::get_cfg_int("MAX_OUT", max_out));
      void'(dvstack_plusargs::get_cfg_int("N_WORDS", n_words));
    endfunction
  endclass

  // ---------------- env ----------------
  class vipdemo_env extends dvstack_base_env;
    `uvm_component_utils(vipdemo_env)
    apb_agent            apb_agt;
    axi_master_agent     axi_m_agt;   // 驱动 DUT 的 AXI4 从口
    axi_slave_agent      axi_s_agt;   // 响应 DUT 的 AXI4 主口（内存模型）
    vipdemo_apb_adapter  apb_adp;
    vipdemo_axi_adapter  axi_adp;
    vipdemo_axi_adapter  copy_adp;
    vipdemo_apb_sb       apb_sb;
    vipdemo_axi_sb       axi_sb;
    vipdemo_copy_sb      copy_sb;
    virtual dvstack_vip_apb_if apb_vif;     // 由 test 在创建后直接赋值
    virtual dvstack_vip_axi_if vip_m_vif;
    virtual dvstack_vip_axi_if vip_s_vif;
    virtual dvstack_clk_rst_if  cr_vif;
    int unsigned max_out = 2;

    function new(string name = "env", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void create_components();
      vipdemo_cfg dcfg;
      if (!$cast(dcfg, cfg)) `uvm_fatal("VIPDEMO", "cfg is not vipdemo_cfg");
      max_out = dcfg.max_out;
      apb_agt = apb_agent::type_id::create("apb_agt", this);
      apb_agt.vif    = apb_vif;
      apb_agt.active = cfg.is_active;
      axi_m_agt = axi_master_agent::type_id::create("axi_m_agt", this);
      axi_m_agt.vif    = vip_m_vif;
      axi_m_agt.active = cfg.is_active;
      axi_s_agt = axi_slave_agent::type_id::create("axi_s_agt", this);
      axi_s_agt.vif    = vip_s_vif;
      axi_s_agt.active = cfg.is_active;
      apb_adp  = vipdemo_apb_adapter::type_id::create("apb_adp", this);
      axi_adp  = vipdemo_axi_adapter::type_id::create("axi_adp", this);
      copy_adp = vipdemo_axi_adapter::type_id::create("copy_adp", this);
      apb_sb   = vipdemo_apb_sb::type_id::create("apb_sb", this);
      axi_sb   = vipdemo_axi_sb::type_id::create("axi_sb", this);
      copy_sb  = vipdemo_copy_sb::type_id::create("copy_sb", this);
    endfunction

    // driver / responder 在 agent 的 build_phase 才创建，这里才能拿到句柄
    virtual function void connect_extra();
      apb_agt.mon.ap.connect(apb_adp.analysis_export);
      apb_adp.ap.connect(apb_sb.act_imp);
      if (cfg.is_active) begin
        axi_master_driver d;
        if (!$cast(d, axi_m_agt.drv)) `uvm_fatal("VIPDEMO", "axi_m_agt.drv is not axi_master_driver")
        d.max_outstanding = max_out;
        d.ap.connect(axi_adp.analysis_export);
        axi_adp.ap.connect(axi_sb.act_imp);
        axi_s_agt.rsp.ap.connect(copy_adp.analysis_export);
        copy_adp.ap.connect(copy_sb.act_imp);
      end
    endfunction
  endclass

  // ---------------- item 序列 ----------------
  class vipdemo_apb_seq extends uvm_sequence #(apb_txn);
    `uvm_object_utils(vipdemo_apb_seq)
    apb_txn t;

    function new(string name = "vipdemo_apb_seq");
      super.new(name);
    endfunction

    virtual task body();
      if (t == null) `uvm_fatal("VIPDEMO", "vipdemo_apb_seq needs a transaction")
      start_item(t);
      finish_item(t);
    endtask
  endclass

  // 一次把整批事务交给 master driver（driver 内按通道排队，可多笔在途），最后等全部完成
  class vipdemo_axi_batch_seq extends uvm_sequence #(axi_txn);
    `uvm_object_utils(vipdemo_axi_batch_seq)
    axi_txn q[$];
    bit     wait_each = 1'b0;

    function new(string name = "vipdemo_axi_batch_seq");
      super.new(name);
    endfunction

    virtual task body();
      foreach (q[i]) begin
        start_item(q[i]);
        finish_item(q[i]);
        if (wait_each) q[i].wait_done();
      end
      if (!wait_each) foreach (q[i]) q[i].wait_done();
    endtask
  endclass

  // ---------------- 虚拟序列 ----------------
  // 一步 = 一次 APB 访问 / 一笔 AXI 事务 / 一条 copy 期望；按登记顺序串行执行，
  // 相邻的 AXI 事务合成一批发出，所以同一批内可以有多笔在途。
  class vipdemo_step;
    bit          is_axi = 1'b0;
    bit          is_copy = 1'b0;
    bit          write  = 1'b0;
    bit [31:0]   addr   = '0;
    bit [31:0]   data   = '0;
    bit [3:0]    id     = '0;
    bit [7:0]    len    = '0;
    bit [1:0]    resp   = 2'b00;   // 期望响应；越界访问填 SLVERR
    bit [31:0]   beats[$];
    bit [3:0]    strbs[$];
    apb_txn      txn;

    function new(bit is_axi = 1'b0);
      this.is_axi = is_axi;
    endfunction
  endclass

  class vipdemo_vseq extends dvstack_base_sequence;
    `uvm_object_utils(vipdemo_vseq)
    vipdemo_step steps[$];

    function new(string name = "vipdemo_vseq");
      super.new(name);
    endfunction

    function void add_apb(bit write, bit [31:0] addr, bit [31:0] data);
      vipdemo_step s = new(1'b0);
      s.write = write;
      s.addr  = addr;
      s.data  = data;
      steps.push_back(s);
    endfunction

    function vipdemo_step begin_axi(bit write, bit [3:0] id, bit [31:0] addr, bit [7:0] len);
      vipdemo_step s = new(1'b1);
      s.write = write;
      s.id    = id;
      s.addr  = addr;
      s.len   = len;
      steps.push_back(s);
      return s;
    endfunction

    function void add_beat(vipdemo_step s, bit [31:0] data, bit [3:0] strb = 4'hF);
      s.beats.push_back(data);
      s.strbs.push_back(strb);
    endfunction

    // copy engine 的期望：只登记，不驱动任何 VIP 事务
    function void add_copy(bit write, bit [31:0] addr, bit [7:0] len);
      vipdemo_step s = new(1'b1);
      s.is_copy = 1'b1;
      s.write   = write;
      s.addr    = addr;
      s.len     = len;
      steps.push_back(s);
    endfunction

    task run_apb(vipdemo_env denv, vipdemo_step s);
      apb_txn         t;
      vipdemo_apb_txn e;
      vipdemo_apb_seq iseq;
      t = apb_txn::type_id::create("t");
      e = vipdemo_apb_txn::type_id::create("e");
      iseq = vipdemo_apb_seq::type_id::create("apb_iseq");
      t.write = s.write;
      t.addr  = s.addr;
      t.wdata = s.data;
      e.write = s.write;
      e.addr  = s.addr;
      e.data  = s.data;
      denv.apb_sb.exp_imp.write(e);
      iseq.t = t;
      s.txn  = t;
      iseq.start(denv.apb_agt.sqr);
    endtask

    task run_axi_batch(vipdemo_env denv, int from, int to);
      vipdemo_axi_batch_seq bseq;
      axi_txn               t;
      vipdemo_axi_txn       e;
      bseq = vipdemo_axi_batch_seq::type_id::create("axi_bseq");
      for (int k = from; k < to; k++) begin
        t = axi_txn::type_id::create("t");
        e = vipdemo_axi_txn::type_id::create("e");
        t.is_write = steps[k].write;
        t.id       = steps[k].id;
        t.addr     = steps[k].addr;
        t.len      = steps[k].len;
        t.size     = 3'd2;
        t.burst    = 2'b01;
        t.alloc_beats();
        if (t.is_write && (steps[k].beats.size() != t.n_beats()))
          `uvm_fatal("VIPDEMO", $sformatf("write at 0x%08h needs %0d beats, got %0d",
                                         t.addr, t.n_beats(), steps[k].beats.size()))
        e.write = t.is_write;
        e.id    = t.id;
        e.addr  = t.addr;
        e.len   = t.len;
        e.exp_resp = steps[k].resp;
        for (int b = 0; b < steps[k].beats.size(); b++) begin
          t.data[b] = steps[k].beats[b];
          t.strb[b] = steps[k].strbs[b];
          e.data.push_back(steps[k].beats[b]);
        end
        denv.axi_sb.exp_imp.write(e);
        bseq.q.push_back(t);
      end
      bseq.start(denv.axi_m_agt.sqr);
    endtask

    // 轮询 STATUS.bit1 直到 copy engine 报 done
    task poll_done(vipdemo_env denv, int unsigned max_polls = 200);
      vipdemo_step s;
      bit          done;
      s = new(1'b0);
      s.addr = 32'h18;
      done = 1'b0;
      for (int k = 0; k < max_polls && !done; k++) begin
        run_apb(denv, s);
        done = s.txn.rdata[1];
      end
      if (!done) `uvm_error("VIPDEMO", "copy engine never reported done")
    endtask

    virtual task body();
      vipdemo_env denv;
      vipdemo_axi_txn e;
      int i, j;
      if (!$cast(denv, env)) `uvm_fatal("VIPDEMO", "env is not vipdemo_env")
      i = 0;
      while (i < steps.size()) begin
        if (steps[i].is_copy) begin
          e = vipdemo_axi_txn::type_id::create("e");
          e.write = steps[i].write;
          e.addr  = steps[i].addr;
          e.len   = steps[i].len;
          denv.copy_sb.exp_imp.write(e);
          i++;
        end else if (!steps[i].is_axi) begin
          run_apb(denv, steps[i]);
          i++;
        end else begin
          // 同方向的相邻事务合成一批：读写混在一批里时读可能先完成，scoreboard 的期望顺序就乱了
          j = i;
          while (j < steps.size() && steps[j].is_axi && !steps[j].is_copy &&
                 (steps[j].write == steps[i].write)) j++;
          run_axi_batch(denv, i, j);
          i = j;
        end
      end
    endtask
  endclass

  // copy 场景：VIP slave 内存预置图样 → APB 配 SRC/DST/LEN 并启动 → 轮询 done → 校验目的区
  class vipdemo_copy_vseq extends vipdemo_vseq;
    `uvm_object_utils(vipdemo_copy_vseq)
    bit [31:0] src   = 32'h0000_0100;
    bit [31:0] dst   = 32'h0000_0800;
    int unsigned n_words = 8;
    bit [31:0] first = 32'hA000_0000;

    function new(string name = "vipdemo_copy_vseq");
      super.new(name);
    endfunction

    virtual task body();
      vipdemo_env denv;
      if (!$cast(denv, env)) `uvm_fatal("VIPDEMO", "env is not vipdemo_env")
      denv.copy_sb.first = first;
      denv.axi_s_agt.rsp.fill(src, n_words, first);
      denv.axi_s_agt.rsp.fill(dst, n_words, 32'h0);
      add_copy(1'b0, src, 8'(n_words - 1));
      add_copy(1'b1, dst, 8'(n_words - 1));
      add_apb(1'b1, 32'h08, src);
      add_apb(1'b1, 32'h0C, dst);
      add_apb(1'b1, 32'h10, n_words);
      add_apb(1'b1, 32'h14, 32'h1);
      super.body();
      poll_done(denv);
      for (int i = 0; i < n_words; i++)
        if (denv.axi_s_agt.rsp.read_word(dst + (i * 4)) != first + i)
          `uvm_error("VIPDEMO", $sformatf("copy dst[0x%08h] = 0x%08h, expect 0x%08h",
                                         dst + (i * 4), denv.axi_s_agt.rsp.read_word(dst + (i * 4)),
                                         first + i))
    endtask
  endclass
endpackage
