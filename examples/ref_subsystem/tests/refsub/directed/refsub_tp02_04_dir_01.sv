// TP-refsub-02.04 dir（负向）：故意把影子模型的期望改错，验证 mismatch 会让 case FAIL 且退出码非 0
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;

class refsub_tp02_04_dir_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp02_04_dir_01)

  function new(string name = "refsub_tp02_04_dir_01", uvm_component parent = null);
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
    refsub_env denv;
    refsub_vseq seq = refsub_vseq::type_id::create("seq");
    if (!$cast(denv, env)) `uvm_fatal("REFSUB", "env is not refsub_env")
    // 往影子模型里塞一个 DUT 没有的字：读回的期望值与 DUT 的空 FIFO SLVERR 必然不一致
    void'(denv.model.fifo_push(32'hBAD0_BAD0));
    seq.add_axi_read(2'd0, 8'h00, 8'd0);
    seq.start(env.vseqr);
  endtask
endclass
