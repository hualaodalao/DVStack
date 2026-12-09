// demo wrapper：把 design 的平铺端口映射到 demo_if；只做端口映射，不写行为逻辑。
// 端口映射表（逐行核对）：
//   DUT 端口   方向  位宽          if 信号
//   clk       in    1            clk_rst_if.clk
//   rst_n     in    1            clk_rst_if.rst_n
//   wr        in    1            dif.wr
//   addr      in    [7:0]        dif.addr
//   wdata     in    [WIDTH-1:0]  dif.wdata
//   rdata     out   [WIDTH-1:0]  dif.rdata
module demo_wrap #(
  parameter int WIDTH = 8,
  parameter int DEPTH = 8
) (
  dvstack_clk_rst_if clk_rst_if,
  demo_if            dif
);
  demo_reg_slave #(
    .WIDTH(WIDTH),
    .DEPTH(DEPTH)
  ) u_dut (
    .clk   (clk_rst_if.clk),
    .rst_n (clk_rst_if.rst_n),
    .wr    (dif.wr),
    .addr  (dif.addr),
    .wdata (dif.wdata),
    .rdata (dif.rdata)
  );
endmodule
