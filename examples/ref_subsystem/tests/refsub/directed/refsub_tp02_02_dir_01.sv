// TP-refsub-02.02 dir：串行突发 len=1..MAX_LEN + 部分 wstrb。
// 每笔写事务后紧跟同样拍数的读事务，期望值由影子模型按拍推算（满/空/部分 strobe 都会体现）。
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;

class refsub_tp02_02_dir_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp02_02_dir_01)

  function new(string name = "refsub_tp02_02_dir_01", uvm_component parent = null);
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
    int max_len;
    refsub_vseq seq;
    refsub_axi_txn t;

    if (!uvm_config_db #(int)::get(this, "", "max_len", max_len)) `uvm_fatal("REFSUB", "no max_len")

    seq = refsub_vseq::type_id::create("seq_burst");
    for (int len = 1; len <= max_len; len++) begin
      t = seq.begin_axi(1'b1, 2'(len), 8'h00, 8'(len));
      for (int i = 0; i <= len; i++) seq.add_beat(t, 32'hB000_0000 + (len << 8) + i, 4'hF);
      seq.add_axi_read(2'(len), 8'h00, 8'(len));
    end
    seq.start(env.vseqr);

    // 部分 wstrb：只有 strobe 全 1 的 beat 入队，整笔事务仍回 SLVERR
    seq = refsub_vseq::type_id::create("seq_partial_strb");
    t = seq.begin_axi(1'b1, 2'd1, 8'h04, 8'd2);
    seq.add_beat(t, 32'hC100_0001, 4'hF);
    seq.add_beat(t, 32'hC100_0002, 4'h3);
    seq.add_beat(t, 32'hC100_0003, 4'hF);
    seq.add_axi_read(2'd1, 8'h04, 8'd2);
    t = seq.begin_axi(1'b1, 2'd2, 8'h08, 8'd1);
    seq.add_beat(t, 32'hC200_0001, 4'h0);
    seq.add_beat(t, 32'hC200_0002, 4'hE);
    seq.add_axi_read(2'd2, 8'h08, 8'd1);
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    seq.start(env.vseqr);
  endtask
endclass
