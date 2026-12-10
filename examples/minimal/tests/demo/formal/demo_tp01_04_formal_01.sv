// 故意写错的性质：读回值应等于写入值，这里写成 +1，期望 sby 报反例（expect: cex）。
module demo_tp01_04_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       wr,
  input logic [7:0] addr,
  input logic [7:0] wdata,
  input logic [7:0] rdata
);
  logic       prev_rst_n = 1'b0;
  logic       prev_wr    = 1'b0;
  logic [7:0] prev_addr  = '0;
  logic [7:0] prev_wdata = '0;

  always @(posedge clk) begin
    prev_rst_n <= rst_n;
    prev_wr    <= wr;
    prev_addr  <= addr;
    prev_wdata <= wdata;

    if (rst_n && prev_rst_n && prev_wr && !wr && addr == prev_addr)
      a_bad_readback: assert (rdata == prev_wdata + 8'h01);
  end
endmodule
