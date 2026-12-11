// TP-refsub-05.01 dir：寄存器模型 frontdoor 访问，镜像值 / 总线响应 / 影子模型三方一致
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;
import refsub_ral_pkg::*;

class refsub_tp05_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp05_01_dir_01)

  function new(string name = "refsub_tp05_01_dir_01", uvm_component parent = null);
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
    refsub_env     denv;
    refsub_regs    m;
    uvm_status_e   status;
    uvm_reg_data_t data;

    if (!$cast(denv, env)) `uvm_fatal("REFSUB", "env is not refsub_env")
    if (denv.ral == null) `uvm_fatal("REFSUB", "env has no ral component; cfg.is_active must be 1")
    if (!$cast(m, denv.ral.model)) `uvm_fatal("REFSUB", "ral model is not refsub_regs")

    // SCRATCH：写后镜像值、影子模型、读回值一致
    m.SCRATCH.write(status, 32'hDEAD_BEEF, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "SCRATCH write");
    check_data(m.SCRATCH.get(), 32'hDEAD_BEEF, "SCRATCH mirror after write");
    check_data(denv.model.scratch, 32'hDEAD_BEEF, "shadow model scratch");
    m.SCRATCH.read(status, data, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "SCRATCH read");
    check_data(data, 32'hDEAD_BEEF, "SCRATCH read data");

    // ID：只读常量；写只读寄存器时总线回 PSLVERR，模型必须报 NOT_OK 且镜像值不被改写
    m.ID.read(status, data, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "ID read");
    check_data(data, 32'h5245_4653, "ID read data");
    m.ID.write(status, 32'hFFFF_FFFF, UVM_FRONTDOOR);
    check_status(status, UVM_NOT_OK, "ID write");
    check_data(m.ID.get(), 32'h5245_4653, "ID mirror after failed write");

    // MAX_LEN / STATUS：模型里标 volatile，读回值以 DUT 为准
    m.MAX_LEN.read(status, data, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "MAX_LEN read");
    check_data(data[7:0], denv.max_len, "MAX_LEN read data");
    m.STATUS.read(status, data, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "STATUS read");
    if (data[0] != 1'b1 || data[1] != 1'b0 || data[15:8] != 8'h00)
      `uvm_error("REFSUB", $sformatf("STATUS expect empty FIFO (empty=1 full=0 count=0), got 0x%0h", data))

    // CTRL：bit0=0 不触发 flush，读回 flush_q
    m.CTRL.write(status, 32'h0, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "CTRL write");
    m.CTRL.read(status, data, UVM_FRONTDOOR);
    check_status(status, UVM_IS_OK, "CTRL read");
    check_data(data[0], 1'b0, "CTRL flush readback");
  endtask

  function void check_status(uvm_status_e got, uvm_status_e exp, string what);
    if (got != exp)
      `uvm_error("REFSUB", $sformatf("%s: status %s, expect %s", what, got.name(), exp.name()))
  endfunction

  function void check_data(uvm_reg_data_t got, uvm_reg_data_t exp, string what);
    if (got != exp)
      `uvm_error("REFSUB", $sformatf("%s: got 0x%0h, expect 0x%0h", what, got, exp))
  endfunction
endclass
