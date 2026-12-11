// TP-vipdemo-01.01 dir：APB3 寄存器读写，只读 / 未映射 / 未对齐访问回 PSLVERR
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import vipdemo_pkg::*;

class vipdemo_tp01_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(vipdemo_tp01_01_dir_01)

  function new(string name = "vipdemo_tp01_01_dir_01", uvm_component parent = null);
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
    vipdemo_vseq seq = vipdemo_vseq::type_id::create("seq");
    seq.add_apb(1'b1, 32'h04, 32'hDEAD_BEEF);   // SCRATCH 写
    seq.add_apb(1'b0, 32'h04, 32'h0);           // SCRATCH 读回
    seq.add_apb(1'b1, 32'h04, 32'h1234_5678);   // SCRATCH 覆盖写
    seq.add_apb(1'b0, 32'h04, 32'h0);           // SCRATCH 再读回
    seq.add_apb(1'b0, 32'h00, 32'h0);           // ID 读
    seq.add_apb(1'b1, 32'h08, 32'h0000_0100);   // SRC 写
    seq.add_apb(1'b1, 32'h0C, 32'h0000_0800);   // DST 写
    seq.add_apb(1'b1, 32'h10, 32'h0000_0008);   // LEN 写
    seq.add_apb(1'b0, 32'h08, 32'h0);
    seq.add_apb(1'b0, 32'h0C, 32'h0);
    seq.add_apb(1'b0, 32'h10, 32'h0);
    seq.add_apb(1'b0, 32'h14, 32'h0);           // CTRL 读回 0
    seq.add_apb(1'b1, 32'h00, 32'hFFFF_FFFF);   // 只读寄存器写 → PSLVERR
    seq.add_apb(1'b1, 32'h18, 32'hFFFF_FFFF);   // 只读寄存器写 → PSLVERR
    seq.add_apb(1'b1, 32'h20, 32'hA5A5_A5A5);   // 未映射写 → PSLVERR
    seq.add_apb(1'b0, 32'h30, 32'h0);           // 未映射读 → PSLVERR
    seq.add_apb(1'b1, 32'h05, 32'h0000_0001);   // 未对齐写 → PSLVERR
    seq.add_apb(1'b0, 32'h04, 32'h0);           // 失败的写没有改到 SCRATCH
    seq.start(env.vseqr);
  endtask
endclass
