// TP-refsub-02.01 dir：串行单拍入队/出队 + STATUS 计数 + 满/空/非法参数/flush 边界。
// 每个 AXI 事务都等到响应才发下一个，所以期望值可以严格按影子模型推算。
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import refsub_pkg::*;

class refsub_tp02_01_dir_01 extends dvstack_base_test;
  `uvm_component_utils(refsub_tp02_01_dir_01)

  function new(string name = "refsub_tp02_01_dir_01", uvm_component parent = null);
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
    int depth;
    int max_len;
    refsub_vseq seq;
    refsub_vseq apb_seq;
    refsub_axi_txn t;

    if (!uvm_config_db #(int)::get(this, "", "fifo_depth", depth)) `uvm_fatal("REFSUB", "no fifo_depth")
    if (!uvm_config_db #(int)::get(this, "", "max_len", max_len)) `uvm_fatal("REFSUB", "no max_len")

    // 单拍入队 → STATUS 计数 → 读回 → STATUS 归零
    seq = refsub_vseq::type_id::create("seq_basic");
    t = seq.begin_axi(1'b1, 2'd0, 8'h00, 8'd0);
    seq.add_beat(t, 32'h1111_1111, 4'hF);
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    seq.add_axi_read(2'd0, 8'h00, 8'd0);
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    seq.start(env.vseqr);

    // 写满 → 再写回 SLVERR → 全部读回 → 再读回 SLVERR
    seq = refsub_vseq::type_id::create("seq_full_empty");
    for (int i = 0; i < depth; i++) begin
      t = seq.begin_axi(1'b1, 2'(i), 8'h00, 8'd0);
      seq.add_beat(t, 32'hA000_0000 + i, 4'hF);
    end
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    t = seq.begin_axi(1'b1, 2'd3, 8'h04, 8'd0);
    seq.add_beat(t, 32'hBAD0_0000, 4'hF);
    for (int i = 0; i < depth; i++) seq.add_axi_read(2'(i), 8'h00, 8'd0);
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    seq.add_axi_read(2'd2, 8'h00, 8'd0);
    seq.start(env.vseqr);

    // 非法参数：len 超限 / size 非 4B / burst 非 INCR / 地址越界 / 地址未对齐
    seq = refsub_vseq::type_id::create("seq_illegal");
    t = seq.begin_axi(1'b1, 2'd1, 8'h00, 8'(max_len + 1));
    for (int i = 0; i <= max_len + 1; i++) seq.add_beat(t, 32'hC000_0000 + i, 4'hF);
    seq.add_axi_read(2'd1, 8'h00, 8'(max_len + 1));
    t = seq.begin_axi(1'b1, 2'd2, 8'h00, 8'd0);
    t.size = 3'd1;
    seq.add_beat(t, 32'hD000_0001, 4'hF);
    t = seq.begin_axi(1'b1, 2'd2, 8'h00, 8'd0);
    t.burst = 2'b00;
    seq.add_beat(t, 32'hD000_0002, 4'hF);
    t = seq.begin_axi(1'b1, 2'd3, 8'h10, 8'd0);
    seq.add_beat(t, 32'hD000_0003, 4'hF);
    seq.add_axi_read(2'd3, 8'h01, 8'd0);
    seq.start(env.vseqr);

    // flush 拍上的写 beat：先入两拍，再让 CTRL flush 写与对齐的写事务并发
    seq = refsub_vseq::type_id::create("seq_flush_write");
    for (int i = 0; i < 2; i++) begin
      t = seq.begin_axi(1'b1, 2'd0, 8'h00, 8'd0);
      seq.add_beat(t, 32'hE000_0000 + i, 4'hF);
    end
    t = seq.begin_axi(1'b1, 2'd1, 8'h00, 8'd0);
    seq.add_beat(t, 32'hE000_00FF, 4'hF);
    t.align_flush = 1'b1;
    apb_seq = refsub_vseq::type_id::create("seq_flush_write_apb");
    apb_seq.add_apb_op(1'b1, 8'h0C, 32'h1);
    apb_seq.start_delay = 12;
    fork
      seq.start(env.vseqr);
      apb_seq.start(env.vseqr);
    join

    seq = refsub_vseq::type_id::create("seq_flush_write_status");
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    seq.start(env.vseqr);

    // flush 拍上的读 beat：先入一拍，再让 CTRL flush 写与对齐的读事务并发
    seq = refsub_vseq::type_id::create("seq_flush_read");
    t = seq.begin_axi(1'b1, 2'd0, 8'h00, 8'd0);
    seq.add_beat(t, 32'hF000_0001, 4'hF);
    t = seq.begin_axi(1'b0, 2'd0, 8'h00, 8'd0);
    t.align_flush = 1'b1;
    apb_seq = refsub_vseq::type_id::create("seq_flush_read_apb");
    apb_seq.add_apb_op(1'b1, 8'h0C, 32'h1);
    apb_seq.start_delay = 8;
    fork
      seq.start(env.vseqr);
      apb_seq.start(env.vseqr);
    join

    seq = refsub_vseq::type_id::create("seq_flush_read_status");
    seq.add_apb_op(1'b0, 8'h08, 32'h0);
    seq.start(env.vseqr);
  endtask
endclass
