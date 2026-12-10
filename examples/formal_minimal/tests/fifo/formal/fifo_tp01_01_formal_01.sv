// 占用量上界、满空标志与指针等价、复位清零、空 FIFO 首拍写入可读回。
// 端口名必须等于 DUT 端口名或内部信号名（wptr / rptr 是内部信号），位宽必须与 DUT 一致。
module fifo_tp01_01_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       push,
  input logic       pop,
  input logic [7:0] wdata,
  input logic [7:0] rdata,
  input logic       full,
  input logic       empty,
  input logic [2:0] wptr,
  input logic [2:0] rptr
);
  logic       prev_rst_n = 1'b0;
  logic       prev_push  = 1'b0;
  logic       prev_pop   = 1'b0;
  logic       prev_full  = 1'b0;
  logic       prev_empty = 1'b0;
  logic [2:0] prev_wptr  = '0;
  logic [2:0] prev_rptr  = '0;
  logic [7:0] prev_wdata = '0;

  wire [2:0] occ = wptr - rptr;

  // 形式化不约束寄存器初值：约束第一拍处于复位，否则 occ 上界在 step 0 就不成立
  initial a_init_in_reset: assume (!rst_n);

  always @(posedge clk) begin
    prev_rst_n <= rst_n;
    prev_push  <= push;
    prev_pop   <= pop;
    prev_full  <= full;
    prev_empty <= empty;
    prev_wptr  <= wptr;
    prev_rptr  <= rptr;
    prev_wdata <= wdata;

    // 占用量不超过 DEPTH（4）
    a_occ_bound: assert (occ <= 3'd4);

    // 满空标志与指针一致
    a_full_eq:  assert (full  == ((wptr[2] != rptr[2]) && (wptr[1:0] == rptr[1:0])));
    a_empty_eq: assert (empty == (wptr == rptr));

    // 复位期间指针清零
    if (!rst_n)
      a_rst_ptr_zero: assert (wptr == 3'd0 && rptr == 3'd0);

    // 有效 push / pop 才推进指针
    if (rst_n && prev_rst_n && prev_push && !prev_full)
      a_wptr_inc: assert (wptr == prev_wptr + 3'd1);
    if (rst_n && prev_rst_n && prev_pop && !prev_empty)
      a_rptr_inc: assert (rptr == prev_rptr + 3'd1);

    // 空 FIFO 写入且不弹出时，下一拍读口给出刚写入的数据
    if (rst_n && prev_rst_n && prev_empty && prev_push && !prev_pop)
      a_first_readback: assert (rdata == prev_wdata);

    // 满状态可达，证明 a_full_eq 的前提不是空真
    c_full_reached: cover (rst_n && full);
  end
endmodule
