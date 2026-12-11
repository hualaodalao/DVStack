// 故意写错的性质：写 SCRATCH 后同地址读回必须等于写入值 + 1。
// 真实语义是读回原值，所以这条必须被 sby 找到反例（expect: cex），
// 用来证明 formal 流程确实在检查，而不是恒真通过。
module refsub_tp04_03_formal_01 (
  input logic        clk,
  input logic        rst_n,
  input logic [7:0]  paddr,
  input logic        psel,
  input logic        penable,
  input logic        pwrite,
  input logic [31:0] pwdata,
  input logic [31:0] prdata
);
  localparam logic [7:0] ADDR_SCRATCH = 8'h04;

  logic        access;
  logic        started    = 1'b0;
  logic        seen_wr    = 1'b0;
  logic [31:0] last_wdata = '0;

  assign access = psel && penable;

  always @(posedge clk) begin
    started <= 1'b1;
    // formal 不给初始状态，DUT 触发器可能从任意值起步，先让复位生效一拍
    if (!started) m_reset_first: assume (!rst_n);

    if (!rst_n) begin
      seen_wr <= 1'b0;
    end else begin
      if (access && !pwrite && (paddr == ADDR_SCRATCH) && seen_wr)
        a_scratch_readback_plus_one: assert (prdata == (last_wdata + 32'd1));
      if (access && pwrite && (paddr == ADDR_SCRATCH)) begin
        seen_wr    <= 1'b1;
        last_wdata <= pwdata;
      end
    end
  end
endmodule
