// C 自检查 case：激励与自检都在 C 侧，agent 被动观测，scoreboard 用 C golden 比对读回值
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import demo_pkg::*;

class demo_tp01_05_c_01 extends dvstack_base_test;
  `uvm_component_utils(demo_tp01_05_c_01)

  function new(string name = "demo_tp01_05_c_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function dvstack_cfg_base create_cfg();
    return demo_cfg::type_id::create("cfg");
  endfunction

  // 总线由 c bridge 驱动，agent 只留 monitor
  virtual function void set_config();
    cfg.is_active = 0;
  endfunction

  virtual function void build_env();
    demo_env denv;
    virtual demo_if vif;
    if (!uvm_config_db #(virtual demo_if)::get(this, "", "vif", vif)) `uvm_fatal("DEMO", "no vif")
    denv = demo_env::type_id::create("env", this);
    denv.vif = vif;
    denv.cr_vif = clk_rst_vif;
    env = denv;
  endfunction

  // 激励由 c bridge 在自己的 run_phase 里跑完，这里不启动序列
  virtual task run_test_sequence(uvm_phase phase);
  endtask
endclass
