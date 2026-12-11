// TP-vipdemo-02.01 dir：AXI4 master VIP 驱动 DUT 从口 RAM——多 ID 多笔在途、突发、部分 strobe、越界 SLVERR
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import vipdemo_pkg::*;

class vipdemo_tp02_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(vipdemo_tp02_01_dir_01)

  function new(string name = "vipdemo_tp02_01_dir_01", uvm_component parent = null);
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
    vipdemo_step s;
    // 4 笔单拍写，MAX_OUT=2 时同时两笔在途
    for (int k = 0; k < 4; k++) begin
      s = seq.begin_axi(1'b1, 4'(k), 32'h0000_0000 + (k * 4), 8'd0);
      seq.add_beat(s, 32'h1000_0000 + k);
    end
    for (int k = 0; k < 4; k++)
      void'(seq.begin_axi(1'b0, 4'(k), 32'h0000_0000 + (k * 4), 8'd0));
    // 4 拍突发写与读回
    s = seq.begin_axi(1'b1, 4'd5, 32'h0000_0100, 8'd3);
    for (int k = 0; k < 4; k++) seq.add_beat(s, 32'h2000_0000 + k);
    void'(seq.begin_axi(1'b0, 4'd5, 32'h0000_0100, 8'd3));
    // 部分 strobe：只改低两字节，读回应保留高两字节的旧值
    s = seq.begin_axi(1'b1, 4'd6, 32'h0000_0000, 8'd0);
    seq.add_beat(s, 32'h0000_ABCD, 4'b0011);
    void'(seq.begin_axi(1'b0, 4'd6, 32'h0000_0000, 8'd0));
    // 越界写：期望 SLVERR 且不改内存
    s = seq.begin_axi(1'b1, 4'd7, 32'h0000_8000, 8'd0);
    s.resp = 2'b10;
    seq.add_beat(s, 32'hBAD0_BAD0);
    seq.start(env.vseqr);
  endtask
endclass
