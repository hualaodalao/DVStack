// TP-refsub-01.02 dir：ID / MAX_LEN 只读不可写，CTRL flush 之后 STATUS 计数归零
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;

class refsub_tp01_02_dir_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp01_02_dir_01)

  function new(string name = "refsub_tp01_02_dir_01", uvm_component parent = null);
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
    refsub_axi_txn t;
    seq.add_apb_op(1'b0, 8'h00, 32'h0);           // ID 读
    seq.add_apb_op(1'b1, 8'h00, 32'hDEAD_BEEF);   // ID 写 → PSLVERR
    seq.add_apb_op(1'b0, 8'h00, 32'h0);           // ID 读回不变
    seq.add_apb_op(1'b0, 8'h10, 32'h0);           // MAX_LEN 读
    seq.add_apb_op(1'b1, 8'h10, 32'h0000_0003);   // MAX_LEN 写 → PSLVERR
    seq.add_apb_op(1'b0, 8'h10, 32'h0);           // MAX_LEN 读回不变
    t = seq.begin_axi(1'b1, 2'd0, 8'h00, 8'd1);   // 两拍写入，让 STATUS 有计数
    seq.add_beat(t, 32'h1111_1111, 4'hF);
    seq.add_beat(t, 32'h2222_2222, 4'hF);
    seq.add_apb_op(1'b0, 8'h08, 32'h0);           // STATUS：count=2
    seq.add_apb_op(1'b1, 8'h0C, 32'h0000_0001);   // CTRL flush
    seq.add_apb_op(1'b0, 8'h08, 32'h0);           // STATUS：count=0、empty=1
    seq.add_apb_op(1'b0, 8'h0C, 32'h0);           // CTRL 读回 0，flush 自清零
    seq.start(env.vseqr);
  endtask
endclass
