// 写后读回一致（端口级）+ 复位期间 mem[0] 为 0（白盒探内部寄存器）。
// 端口名必须等于 DUT 端口名或内部信号名；数组元素写转义标识符，位宽必须与 DUT 一致。
module demo_tp01_03_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       wr,
  input logic [7:0] addr,
  input logic [7:0] wdata,
  input logic [7:0] rdata,
  input logic [7:0] \mem[0]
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
      a_write_readback: assert (rdata == prev_wdata);

    // 复位期间 mem[0] 保持 0
    if (!rst_n)
      a_rst_mem0_zero: assert (\mem[0] == 8'h00);

    // 场景可达性：让 cover 模式确认上面两条 assert 的前提不是空真
    c_write_then_read: cover (rst_n && prev_rst_n && prev_wr && !wr && addr == prev_addr);
  end
endmodule
