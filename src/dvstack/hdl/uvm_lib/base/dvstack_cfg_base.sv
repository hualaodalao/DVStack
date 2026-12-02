// cfg 对象基类：dv 传入的 +DV_TEST/+DV_CFG/+DV_SEED 在此解析，用户 cfg 继承后只补自己的字段（apply_cfg）
class dvstack_cfg_base extends uvm_object;
  `uvm_object_utils(dvstack_cfg_base)

  string test_id = "";        // +DV_TEST：testplan 侧的 case 名
  string cfg_name = "default"; // +DV_CFG：tb/<dut>/configs/<cfg>.yaml 的名字
  int unsigned seed = 1;       // +DV_SEED
  bit is_active = 1;           // agent 缺省 active，passive 环境由 set_config() 改为 0
  real drain_time_ns = 100.0;
  bit wait_rst = 1;

  function new(string name = "dvstack_cfg_base");
    super.new(name);
  endfunction

  // 基类流程调用，用户不覆盖
  function void load();
    void'(dvstack_plusargs::get_str("DV_TEST", test_id));
    void'(dvstack_plusargs::get_str("DV_CFG", cfg_name));
    void'(dvstack_plusargs::get_int("DV_SEED", seed));
    apply_cfg();
  endfunction

  // 用户 hook：读 tb config 的 plusargs，用 dvstack_plusargs::get_cfg_str/get_cfg_int("<KEY>", ...)
  virtual function void apply_cfg();
  endfunction

  virtual function string convert2string();
    return $sformatf("cfg=%s test=%s seed=%0d active=%0b", cfg_name, test_id, seed, is_active);
  endfunction
endclass
