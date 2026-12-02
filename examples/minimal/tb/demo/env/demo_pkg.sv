// demo 环境：全部继承 dvstack 骨架，只实现 hook。作为 user tb 的最小复用样板。
package demo_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"
  import dvstack_pkg::*;

  typedef class demo_env;

  class demo_txn extends uvm_sequence_item;
    rand bit [7:0] addr;
    rand bit [7:0] data;     // 写入值
    bit [7:0] rdata;         // monitor 采样到的读回值
    `uvm_object_utils(demo_txn)
    function new(string name = "demo_txn");
      super.new(name);
    endfunction
    function string convert2string();
      return $sformatf("addr=%0d data=%0d rdata=%0d", addr, data, rdata);
    endfunction
  endclass

  class demo_cfg extends dvstack_cfg_base;
    int unsigned n_writes = 4;
    bit inject_error = 0;   // 演示 FAIL 判定：driver 故意写错值
    `uvm_object_utils(demo_cfg)
    function new(string name = "demo_cfg");
      super.new(name);
    endfunction
    virtual function void apply_cfg();
      void'(dvstack_plusargs::get_cfg_int("N_WRITES", n_writes));
    endfunction
  endclass

  class demo_driver extends dvstack_driver_base #(demo_txn, demo_txn);
    `uvm_component_utils(demo_driver)
    virtual demo_if vif;
    demo_cfg dcfg;
    uvm_analysis_port #(demo_txn) exp_ap;   // 驱动出去的期望值 → scoreboard.exp_imp

    function new(string name = "drv", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
      exp_ap = new("exp_ap", this);
      if (!$cast(dcfg, cfg)) `uvm_fatal("DEMO", "cfg is not demo_cfg")
    endfunction

    task run_phase(uvm_phase phase);
      vif.wr    <= 1'b0;
      vif.addr  <= 8'h0;
      vif.wdata <= 8'h0;
      super.run_phase(phase);
    endtask

    // 每个写占 2 个周期：negedge 置 wr=1 → DUT 在 posedge 写入 → negedge 撤 wr → 下一周期为读回窗口
    virtual task drive_item(demo_txn t);
      bit [7:0] val;
      val = dcfg.inject_error ? (t.data ^ 8'hA5) : t.data;
      exp_ap.write(t);
      @(negedge vif.clk);
      vif.wr    <= 1'b1;
      vif.addr  <= t.addr;
      vif.wdata <= val;
      @(negedge vif.clk);
      vif.wr    <= 1'b0;
      @(negedge vif.clk);
    endtask
  endclass

  class demo_monitor extends dvstack_monitor_base #(demo_txn);
    `uvm_component_utils(demo_monitor)
    virtual demo_if vif;
    demo_txn pend_q[$];
    bit prev_wr = 0;

    function new(string name = "mon", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    function void build_phase(uvm_phase phase);
      super.build_phase(phase);
    endfunction

    // 写沿只记录；下一拍（写入已生效、addr 仍保持）才采 rdata 发出事务
    virtual task observe(output demo_txn t);
      demo_txn w;
      t = null;
      @(posedge vif.clk);
      if (vif.wr) begin
        w = demo_txn::type_id::create("w");
        w.addr = vif.addr;
        w.data = vif.wdata;
        pend_q.push_back(w);
      end
      if (prev_wr && pend_q.size() != 0) begin
        t = pend_q.pop_front();
        t.rdata = vif.rdata;
      end
      prev_wr = vif.wr;
    endtask
  endclass

  class demo_agent extends dvstack_agent_base #(demo_txn, demo_txn);
    `uvm_component_utils(demo_agent)
    virtual demo_if vif;                     // 由 env 在创建后直接赋值
    function new(string name = "agent", uvm_component parent = null);
      super.new(name, parent);
    endfunction
    virtual function dvstack_monitor_base #(demo_txn) create_monitor();
      demo_monitor m = demo_monitor::type_id::create("mon", this);
      m.vif = vif;
      return m;
    endfunction
    virtual function dvstack_driver_base #(demo_txn, demo_txn) create_driver();
      demo_driver d = demo_driver::type_id::create("drv", this);
      d.vif = vif;
      return d;
    endfunction
  endclass

  class demo_scoreboard extends dvstack_scoreboard_base #(demo_txn);
    `uvm_component_utils(demo_scoreboard)
    function new(string name = "sb", uvm_component parent = null);
      super.new(name, parent);
    endfunction
    // 期望来自 driver 的写入值；实际为 monitor 看到的写入值 + 下一拍读回值，三者都须一致
    virtual function bit compare(demo_txn expected, demo_txn actual);
      return (expected.addr == actual.addr) && (expected.data == actual.data) && (actual.rdata == actual.data);
    endfunction
    virtual function string item_str(demo_txn t);
      return t.convert2string();
    endfunction
  endclass

  class demo_coverage extends dvstack_coverage_base #(demo_txn);
    demo_txn last_t;
    covergroup cg_demo_tp01_01;
      option.per_instance = 1;
      cp_addr: coverpoint last_t.addr { bins low = {[0:3]}; bins high = {[4:7]}; }
      cp_rdata_match: coverpoint (last_t.rdata == last_t.data) { bins match = {1}; bins mismatch = {0}; }
    endgroup
    `uvm_component_utils(demo_coverage)
    function new(string name = "cov", uvm_component parent = null);
      super.new(name, parent);
      cg_demo_tp01_01 = new();
    endfunction
    virtual function void sample(demo_txn t);
      last_t = t;
      cg_demo_tp01_01.sample();
    endfunction
  endclass

  class demo_env extends dvstack_base_env;
    `uvm_component_utils(demo_env)
    demo_agent agt;
    demo_scoreboard sb;
    demo_coverage cov;
    virtual demo_if vif;                     // 由 test 在创建后直接赋值
    function new(string name = "env", uvm_component parent = null);
      super.new(name, parent);
    endfunction
    virtual function void create_components();
      agt = demo_agent::type_id::create("agt", this);
      agt.vif = vif;
      sb  = demo_scoreboard::type_id::create("sb", this);
      cov = demo_coverage::type_id::create("cov", this);
    endfunction
    virtual function void connect_extra();
      demo_driver drv;
      if (cfg.is_active) begin
        if (!$cast(drv, agt.drv)) `uvm_fatal("DEMO", "agt.drv is not demo_driver")
        drv.exp_ap.connect(sb.exp_imp);
      end
      agt.mon.ap.connect(sb.act_imp);
      agt.mon.ap.connect(cov.analysis_export);
    endfunction
  endclass

  // item 序列：在 agent sequencer 上产生 n 个写事务；pick() 决定取值方式
  class demo_item_sequence extends uvm_sequence #(demo_txn);
    `uvm_object_utils(demo_item_sequence)
    int unsigned n = 4;
    function new(string name = "demo_item_sequence");
      super.new(name);
    endfunction
    virtual function void pick(demo_txn t);
      if (!t.randomize() with { t.addr < 8; }) `uvm_fatal("DEMO", "randomize failed")
    endfunction
    task body();
      demo_txn t;
      repeat (n) begin
        t = demo_txn::type_id::create("t");
        start_item(t);
        pick(t);
        finish_item(t);
      end
    endtask
  endclass

  // 定向 item 序列：pick() 从 fixed_q 顺序取值
  class demo_fixed_item_sequence extends demo_item_sequence;
    `uvm_object_utils(demo_fixed_item_sequence)
    typedef struct packed { bit [7:0] addr; bit [7:0] data; } pair_t;
    pair_t q[$];
    int unsigned idx = 0;
    function new(string name = "demo_fixed_item_sequence");
      super.new(name);
    endfunction
    virtual function void pick(demo_txn t);
      t.addr = q[idx].addr;
      t.data = q[idx].data;
      idx++;
    endfunction
  endclass

  // 虚拟序列：经 env.vseqr 启动，item 序列再起在 agent sequencer 上；fixed_q 非空时走定向
  class demo_write_vseq extends dvstack_base_sequence;
    `uvm_object_utils(demo_write_vseq)
    bit [7:0] fixed_addr[$];
    bit [7:0] fixed_data[$];
    function new(string name = "demo_write_vseq");
      super.new(name);
    endfunction
    task body();
      demo_env denv;
      demo_cfg dcfg;
      if (!$cast(denv, env)) `uvm_fatal("DEMO", "env is not demo_env")
      if (!$cast(dcfg, cfg)) `uvm_fatal("DEMO", "cfg is not demo_cfg")
      if (fixed_addr.size() != 0) begin
        demo_fixed_item_sequence fs = demo_fixed_item_sequence::type_id::create("iseq_fixed");
        foreach (fixed_addr[i]) fs.q.push_back('{fixed_addr[i], fixed_data[i]});
        fs.n = fixed_addr.size();
        fs.start(denv.agt.sqr);
      end else begin
        demo_item_sequence iseq = demo_item_sequence::type_id::create("iseq");
        iseq.n = dcfg.n_writes;
        iseq.start(denv.agt.sqr);
      end
    endtask
  endclass
endpackage
