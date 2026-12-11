// TP-vipdemo-03.01 dir：copy engine 经 AXI4 主口从 VIP slave 内存搬 8 个字，目的区逐字校验
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import vipdemo_pkg::*;

class vipdemo_tp03_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(vipdemo_tp03_01_dir_01)

  function new(string name = "vipdemo_tp03_01_dir_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function dvstack_cfg_base create_cfg();
    return vipdemo_cfg::type_id::create("cfg");
  endfunction

  virtual function void build_env();
    vipdemo_env denv;
    virtual dvstack_vip_apb_if apb_vif;
    virtual dvstack_vip_axi_if vip_m_vif;
    virtual dvstack_vip_axi_if vip_s_vif;
    if (!uvm_config_db #(virtual dvstack_vip_apb_if)::get(this, "", "apb_vif", apb_vif))
      `uvm_fatal("VIPDEMO", "no apb_vif")
    if (!uvm_config_db #(virtual dvstack_vip_axi_if)::get(this, "", "vip_m_vif", vip_m_vif))
      `uvm_fatal("VIPDEMO", "no vip_m_vif")
    if (!uvm_config_db #(virtual dvstack_vip_axi_if)::get(this, "", "vip_s_vif", vip_s_vif))
      `uvm_fatal("VIPDEMO", "no vip_s_vif")
    denv = vipdemo_env::type_id::create("env", this);
    denv.apb_vif   = apb_vif;
    denv.vip_m_vif = vip_m_vif;
    denv.vip_s_vif = vip_s_vif;
    denv.cr_vif    = clk_rst_vif;
    env = denv;
  endfunction

  virtual task run_test_sequence(uvm_phase phase);
    vipdemo_copy_vseq seq = vipdemo_copy_vseq::type_id::create("seq");
    seq.src     = 32'h0000_0100;
    seq.dst     = 32'h0000_0800;
    seq.n_words = 8;
    seq.first   = 32'hA000_0000;
    seq.start(env.vseqr);
  endtask
endclass
