// 故意写错的占用量上界：FIFO 写满时 occ == 4，sby 应当给出反例。
module fifo_tp01_02_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic [2:0] wptr,
  input logic [2:0] rptr
);
  wire [2:0] occ = wptr - rptr;

  always @(posedge clk) begin
    if (rst_n)
      a_bad_occ_bound: assert (occ <= 3'd3);
  end
endmodule
