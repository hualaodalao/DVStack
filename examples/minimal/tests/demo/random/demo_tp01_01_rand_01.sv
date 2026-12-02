// random case：n_writes 个受约束随机写，seed 由 dv 传入
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import demo_pkg::*;

class demo_tp01_01_rand_01 extends dvstack_base_test;
  `uvm_component_utils(demo_tp01_01_rand_01)

  function new(string name = "demo_tp01_01_rand_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function dvstack_cfg_base create_cfg();
    return demo_cfg::type_id::create("cfg");
  endfunction

  virtual function void build_env();
    demo_env denv;
    virtual demo_if vif;
    if (!uvm_config_db #(virtual demo_if)::get(this, "", "vif", vif)) `uvm_fatal("DEMO", "no vif")
    denv = demo_env::type_id::create("env", this);
    denv.vif = vif;
    env = denv;
  endfunction

  virtual task run_test_sequence(uvm_phase phase);
    demo_write_vseq seq = demo_write_vseq::type_id::create("seq");
    seq.start(env.vseqr);
  endtask
endclass
