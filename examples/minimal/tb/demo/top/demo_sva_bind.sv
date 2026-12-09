// demo 断言 bind：挂在 DUT 模块上，不改 design 源码。Verilator 由 dv build 固定加 --assert。
module demo_sva (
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
    // 写脉冲结束的下一拍，同地址读回值必须等于刚写入的值
    if (rst_n && prev_rst_n && prev_wr && !wr && addr == prev_addr)
      assert (rdata == prev_wdata);
  end
endmodule

bind demo_reg_slave demo_sva u_demo_sva (
  .clk   (clk),
  .rst_n (rst_n),
  .wr    (wr),
  .addr  (addr),
  .wdata (wdata),
  .rdata (rdata)
);
