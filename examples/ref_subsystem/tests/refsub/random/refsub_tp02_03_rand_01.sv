// TP-refsub-02.03 rand：并发多 ID + outstanding + 跨 ID 乱序。
// 流量分阶段：写满 → 并发读空 → 补写 → 并发读回；并发阶段只用合法参数，不碰满 / 空 / flush。
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;

class refsub_tp02_03_rand_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp02_03_rand_01)

  function new(string name = "refsub_tp02_03_rand_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function dvstack_cfg_base create_cfg();
    return refsub_cfg::type_id::create("cfg");
  endfunction

  virtual function void build_env();
    refsub_env denv;
    virtual refsub_apb_if apb_vif;
    virtual refsub_axi_if axi_vif;
    if (!uvm_config_db #(virtual refsub_apb_if)::get(this, "", "apb_vif", apb_vif))
      `uvm_fatal("REFSUB", "no apb_vif")
    if (!uvm_config_db #(virtual refsub_axi_if)::get(this, "", "axi_vif", axi_vif))
      `uvm_fatal("REFSUB", "no axi_vif")
    denv = refsub_env::type_id::create("env", this);
    denv.apb_vif = apb_vif;
    denv.axi_vif = axi_vif;
    denv.cr_vif  = clk_rst_vif;
    env = denv;
  endfunction

  virtual task run_test_sequence(uvm_phase phase);
    refsub_conc_vseq seq;
    seq = refsub_conc_vseq::type_id::create("seq");
    seq.start(env.vseqr);
  endtask
endclass
