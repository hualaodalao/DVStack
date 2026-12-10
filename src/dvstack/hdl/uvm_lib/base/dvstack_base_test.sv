// test 基类：build/run/final 流程固化；用户只实现 create_cfg / set_config / build_env / run_test_sequence
class dvstack_base_test extends uvm_test;
  `uvm_component_utils(dvstack_base_test)

  dvstack_cfg_base cfg;
  dvstack_base_env env;
  virtual dvstack_clk_rst_if clk_rst_vif;
  bit has_clk_rst = 0;       // 本机仿真器不允许 virtual interface 与 null 比较，用标志位记录是否拿到

  function new(string name = "dvstack_base_test", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    cfg = create_cfg();
    cfg.load();
    set_config();
    // 先取 clk/rst 接口，用户 build_env() 里才能把它往下传给 env / 桥
    has_clk_rst = uvm_config_db #(virtual dvstack_clk_rst_if)::get(this, "", "clk_rst_vif", clk_rst_vif);
    build_env();
    if (env == null) begin
      `uvm_fatal("DVSTACK", "build_env() did not assign env; it must type_id::create a dvstack_base_env into env")
    end
    env.cfg = cfg;
  endfunction

  // 此时全部 component 已建好，按层次给每个 component 设 RNG 起点，同 seed 可复现（序列/事务对象经 +UVM_SEED）
  function void start_of_simulation();
    reseed_components(this, cfg.seed);
  endfunction

  task run_phase(uvm_phase phase);
    phase.raise_objection(this, "dvstack_base_test");
    if (has_clk_rst && cfg.wait_rst) begin
      wait (clk_rst_vif.rst_n === 1'b1);
    end
    run_test_sequence(phase);
    #(cfg.drain_time_ns);
    phase.drop_objection(this, "dvstack_base_test");
  endtask

  function void report_phase(uvm_phase phase);
    uvm_report_server svr;
    int unsigned err;
    string status;
    bit ok;
    bit c_case;
    int fd = 0;
    string result_file;

    svr = uvm_report_server::get_server();
    err = svr.get_severity_count(UVM_ERROR) + svr.get_severity_count(UVM_FATAL);
    ok = (err == 0) && (dvstack_metrics::mismatches == 0);
    c_case = dvstack_metrics::is_c_case(cfg.test_id);
    // C 侧明确报 FAIL 一律 FAIL；c case 没回报 PASS 也 FAIL（跑完没报错不算自检通过）
    if (dvstack_metrics::c_status == dvstack_metrics::C_STATUS_FAIL) ok = 0;
    if (c_case && dvstack_metrics::c_status != dvstack_metrics::C_STATUS_PASS) begin
      ok = 0;
      `uvm_error("DVSTACK", $sformatf("c case %s did not report DV_STATUS_PASS (c_status=%0d)",
                                      cfg.test_id, dvstack_metrics::c_status))
    end
    status = ok ? "PASS" : "FAIL";

    `uvm_info("DVSTACK", $sformatf("cfg: %s", cfg.convert2string()), UVM_LOW)
    `uvm_info("DVSTACK", $sformatf("compared=%0d mismatches=%0d uvm_errors=%0d c_status=%0d",
                                   dvstack_metrics::compared, dvstack_metrics::mismatches, err,
                                   dvstack_metrics::c_status), UVM_LOW)
    $display("DV_RESULT: TEST=%s CONFIG=%s SEED=%0d STATUS=%s", cfg.test_id, cfg.cfg_name, cfg.seed, status);

    if ($value$plusargs("DV_RESULT_FILE=%s", result_file)) begin
      fd = $fopen(result_file, "w");
      if (fd != 0) begin
        $fwrite(fd, "test: %s\nconfig: %s\nseed: %0d\nstatus: %s\n", cfg.test_id, cfg.cfg_name, cfg.seed, status);
        $fwrite(fd, "compared: %0d\nmismatches: %0d\nuvm_errors: %0d\nc_status: %0d\n", dvstack_metrics::compared,
                dvstack_metrics::mismatches, err, dvstack_metrics::c_status);
        $fclose(fd);
      end
    end
    dvstack_metrics::exit_status = ok ? 0 : 1;
    if (!ok) begin
      $fatal(1, "DV_RESULT: STATUS=FAIL");
    end
  endfunction

  // 用户 hook：返回自己的 cfg（继承 dvstack_cfg_base）
  virtual function dvstack_cfg_base create_cfg();
    return dvstack_cfg_base::type_id::create("cfg");
  endfunction

  // 用户 hook：按 cfg 调整环境（is_active、factory override 等），在 env 创建前调用
  virtual function void set_config();
  endfunction

  // 用户 hook：env = <dut>_env::type_id::create("env", this)
  virtual function void build_env();
  endfunction

  // 用户 hook：seq = <seq>::type_id::create("seq"); seq.start(env.vseqr)
  virtual task run_test_sequence(uvm_phase phase);
    `uvm_info("DVSTACK", "dvstack_base_test: override run_test_sequence()", UVM_LOW)
  endtask

  function void reseed_components(uvm_component c, int unsigned seed);
    uvm_component children[$];
    c.srandom(seed + hash_name(c.get_full_name()));
    c.get_children(children);
    foreach (children[i]) reseed_components(children[i], seed);
  endfunction

  function int unsigned hash_name(string s);
    int unsigned h = 2166136261;
    foreach (s[i]) begin
      h = (h ^ int'(s[i])) * 16777619;
    end
    return h;
  endfunction
endclass
