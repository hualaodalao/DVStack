// refsub 断言 bind：挂在 DUT 子模块上，不改 design 源码。Verilator 由 dv build 固定加 --assert。
// APB3：PENABLE 只能在 PSEL 之后，PSLVERR 只在 access 相有效，PREADY 恒为 1（零等待）。
module refsub_apb_sva (
  input logic       clk,
  input logic       rst_n,
  input logic       psel,
  input logic       penable,
  input logic       pready,
  input logic       pslverr
);
  always @(posedge clk) begin
    if (rst_n) begin
      a_penable_needs_psel: assert (!(penable && !psel));
      a_slverr_in_access:   assert (!pslverr || (psel && penable));
      a_pready_always_high: assert (pready);
    end
  end
endmodule

bind refsub_apb_regs refsub_apb_sva u_refsub_apb_sva (
  .clk     (clk),
  .rst_n   (rst_n),
  .psel    (psel),
  .penable (penable),
  .pready  (pready),
  .pslverr (pslverr)
);

// AXI4：五个通道的 valid 必须保持到 ready；B 按 AW 接受顺序返回且 bid 对得上；
// R 的 rid 必须有在途的 AR。拍数与数据一致性由 scoreboard 按影子模型比对。
module refsub_axi_sva #(
  parameter int IDW     = 2,
  parameter int MAX_OUT = 4
) (
  input logic          clk,
  input logic          rst_n,
  input logic          awvalid,
  input logic          awready,
  input logic          wvalid,
  input logic          wready,
  input logic          bvalid,
  input logic          bready,
  input logic          arvalid,
  input logic          arready,
  input logic          rvalid,
  input logic          rready,
  input logic          rlast,
  input logic [IDW-1:0] awid,
  input logic [IDW-1:0] bid,
  input logic [IDW-1:0] arid,
  input logic [IDW-1:0] rid
);
  localparam int NID = 1 << IDW;

  logic          aw_pend, w_pend, b_pend, ar_pend, r_pend;
  logic [IDW-1:0] aw_q [0:MAX_OUT-1];
  int unsigned   aw_wr, aw_rd, aw_cnt;
  int unsigned   ar_cnt [0:NID-1];

  wire aw_fire = awvalid && awready;
  wire b_fire  = bvalid && bready;
  wire ar_fire = arvalid && arready;
  wire r_done  = rvalid && rready && rlast;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      aw_pend <= 1'b0;
      w_pend  <= 1'b0;
      b_pend  <= 1'b0;
      ar_pend <= 1'b0;
      r_pend  <= 1'b0;
      aw_wr   <= 0;
      aw_rd   <= 0;
      aw_cnt  <= 0;
      for (int k = 0; k < MAX_OUT; k++) aw_q[k] <= '0;
      for (int k = 0; k < NID; k++) ar_cnt[k] <= 0;
    end else begin
      aw_pend <= awvalid && !awready;
      w_pend  <= wvalid && !wready;
      b_pend  <= bvalid && !bready;
      ar_pend <= arvalid && !arready;
      r_pend  <= rvalid && !rready;
      if (aw_fire) begin
        aw_q[aw_wr] <= awid;
        aw_wr <= (aw_wr == MAX_OUT - 1) ? 0 : aw_wr + 1;
      end
      if (b_fire) aw_rd <= (aw_rd == MAX_OUT - 1) ? 0 : aw_rd + 1;
      aw_cnt <= aw_cnt + (aw_fire ? 1 : 0) - (b_fire ? 1 : 0);
      for (int k = 0; k < NID; k++) begin
        int unsigned nxt;
        nxt = ar_cnt[k];
        if (ar_fire && (arid == IDW'(k))) nxt++;
        if (r_done && (rid == IDW'(k))) nxt--;
        ar_cnt[k] <= nxt;
      end
    end
  end

  always @(posedge clk) begin
    if (rst_n) begin
      a_awvalid_hold:    assert (!aw_pend || awvalid);
      a_wvalid_hold:     assert (!w_pend || wvalid);
      a_bvalid_hold:     assert (!b_pend || bvalid);
      a_arvalid_hold:    assert (!ar_pend || arvalid);
      a_rvalid_hold:     assert (!r_pend || rvalid);
      a_bid_order:       assert (!b_fire || ((aw_cnt != 0) && (bid == aw_q[aw_rd])));
      a_rid_outstanding: assert (!r_done || (ar_cnt[rid] != 0));
    end
  end
endmodule

bind refsub_axi_fifo refsub_axi_sva #(
  .IDW    (IDW),
  .MAX_OUT(MAX_OUT)
) u_refsub_axi_sva (
  .clk     (clk),
  .rst_n   (rst_n),
  .awvalid (awvalid),
  .awready (awready),
  .wvalid  (wvalid),
  .wready  (wready),
  .bvalid  (bvalid),
  .bready  (bready),
  .arvalid (arvalid),
  .arready (arready),
  .rvalid  (rvalid),
  .rready  (rready),
  .rlast   (rlast),
  .awid    (awid),
  .bid     (bid),
  .arid    (arid),
  .rid     (rid)
);
