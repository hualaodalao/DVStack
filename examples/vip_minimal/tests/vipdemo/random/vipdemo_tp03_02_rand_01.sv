// TP-vipdemo-03.02 rand：copy engine 随机字数与随机源/目的地址，数据图样随机
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import vipdemo_pkg::*;

class vipdemo_tp03_02_rand_01 extends dvstack_base_test;
  `uvm_component_utils(vipdemo_tp03_02_rand_01)

  function new(string name = "vipdemo_tp03_02_rand_01", uvm_component parent = null);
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
    vipdemo_cfg      dcfg;
    if (!$cast(dcfg, cfg)) `uvm_fatal("VIPDEMO", "cfg is not vipdemo_cfg")
    seq.n_words = $urandom_range(dcfg.n_words, 1);
    seq.src     = 32'h0000_0000 + ($urandom_range(255) << 2);
    seq.dst     = 32'h0000_2000 + ($urandom_range(255) << 2);
    seq.first   = $urandom;
    seq.start(env.vseqr);
  endtask
endclass
