// TP-refsub-01.01 dir：APB 写 SCRATCH 读回一致，并覆盖五个寄存器、未映射地址与只读写错误
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;

class refsub_tp01_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp01_01_dir_01)

  function new(string name = "refsub_tp01_01_dir_01", uvm_component parent = null);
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
    refsub_vseq seq = refsub_vseq::type_id::create("seq");
    seq.add_apb_op(1'b1, 8'h04, 32'hDEAD_BEEF);   // SCRATCH 写
    seq.add_apb_op(1'b0, 8'h04, 32'h0);           // SCRATCH 读回
    seq.add_apb_op(1'b1, 8'h04, 32'h1234_5678);   // SCRATCH 覆盖写
    seq.add_apb_op(1'b0, 8'h04, 32'h0);           // SCRATCH 再读回
    seq.add_apb_op(1'b0, 8'h00, 32'h0);           // ID 读
    seq.add_apb_op(1'b0, 8'h08, 32'h0);           // STATUS 读（空 FIFO）
    seq.add_apb_op(1'b0, 8'h0C, 32'h0);           // CTRL 读
    seq.add_apb_op(1'b0, 8'h10, 32'h0);           // MAX_LEN 读
    seq.add_apb_op(1'b1, 8'h0C, 32'h0);           // CTRL 写 bit0=0，不触发 flush
    seq.add_apb_op(1'b1, 8'h00, 32'hFFFF_FFFF);   // 只读寄存器写 → PSLVERR
    seq.add_apb_op(1'b1, 8'h08, 32'hFFFF_FFFF);   // 只读寄存器写 → PSLVERR
    seq.add_apb_op(1'b1, 8'h10, 32'hFFFF_FFFF);   // 只读寄存器写 → PSLVERR
    seq.add_apb_op(1'b1, 8'h20, 32'hA5A5_A5A5);   // 未映射写 → PSLVERR
    seq.add_apb_op(1'b0, 8'h30, 32'h0);           // 未映射读 → PSLVERR
    seq.add_apb_op(1'b0, 8'h04, 32'h0);           // 确认失败的写没有改到 SCRATCH
    seq.start(env.vseqr);
  endtask
endclass
