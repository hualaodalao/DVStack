// directed case：定向写 4 个寄存器，scoreboard 比对写入值与读回值
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import demo_pkg::*;

class demo_tp01_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(demo_tp01_01_dir_01)

  function new(string name = "demo_tp01_01_dir_01", uvm_component parent = null);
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
    seq.fixed_addr = {8'd0, 8'd3, 8'd5, 8'd7};
    seq.fixed_data = {8'h11, 8'h22, 8'h33, 8'h44};
    seq.start(env.vseqr);
  endtask
endclass
