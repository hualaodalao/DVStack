// 由 rtl/async_fifo.sv 在 `ifdef FORMAL 下 include，属性直接引用 DUT 内部信号。
// NHELPERS 控制辅助引理条数（0 = 只留目标性质），用来测 helper 数量对求解时间的影响。
parameter int NHELPERS = 20;
// MUT_PROP=1 时把不溢出性质故意写强一格，用来观察「性质为假」时各路线给什么
parameter bit MUT_PROP = 1'b0;

localparam int OCC_BOUND = MUT_PROP ? (DEPTH - 1) : DEPTH;

function automatic logic [ADDR_W:0] bin2(input logic [ADDR_W:0] g);
  bin2[ADDR_W] = g[ADDR_W];
  for (int i = ADDR_W-1; i >= 0; i--) bin2[i] = bin2[i+1] ^ g[i];
endfunction

function automatic logic [ADDR_W:0] bin2gray(input logic [ADDR_W:0] b);
  bin2gray = (b >> 1) ^ b;
endfunction

function automatic logic onehot1(input logic [ADDR_W:0] v);
  onehot1 = (v != '0) && ((v & (v - 1'b1)) == '0);
endfunction

// ---- 环境约束（必须人工 review：assume 写错等于把真 bug 排除掉）----
// 两侧复位同拍，且初始为低、释放后不再拉低
logic f_past_valid = 1'b0;
always @($global_clock) f_past_valid <= 1'b1;

initial assume (!wrst_n && !rrst_n);
always @($global_clock) begin
  assume (wrst_n == rrst_n);
  if (f_past_valid && $past(wrst_n)) assume (wrst_n);
end

// ---- 同步器历史（白盒引理用）----
logic [ADDR_W:0] rptr_hist0, rptr_hist1;
logic [ADDR_W:0] wptr_hist0, wptr_hist1;

always_ff @(posedge wclk or negedge wrst_n)
  if (!wrst_n) begin
    rptr_hist0 <= '0;
    rptr_hist1 <= '0;
  end else begin
    rptr_hist0 <= rptr_gray;
    rptr_hist1 <= rptr_hist0;
  end

always_ff @(posedge rclk or negedge rrst_n)
  if (!rrst_n) begin
    wptr_hist0 <= '0;
    wptr_hist1 <= '0;
  end else begin
    wptr_hist0 <= wptr_gray;
    wptr_hist1 <= wptr_hist0;
  end

// ---- 上一步采样（multiclock 下 $past 语义不可靠，改用显式寄存器）----
logic [ADDR_W:0] f_wptr_gray_prev, f_wptr_bin_prev;
logic            f_wr_en_prev, f_w_prev_valid;
logic [ADDR_W:0] f_rptr_gray_prev, f_rptr_bin_prev;
logic            f_rd_en_prev, f_r_prev_valid;

always_ff @(posedge wclk or negedge wrst_n)
  if (!wrst_n) begin
    f_wptr_gray_prev <= '0;
    f_wptr_bin_prev  <= '0;
    f_wr_en_prev     <= 1'b0;
    f_w_prev_valid   <= 1'b0;
  end else begin
    f_wptr_gray_prev <= wptr_gray;
    f_wptr_bin_prev  <= wptr_bin;
    f_wr_en_prev     <= wr_en;
    f_w_prev_valid   <= 1'b1;
  end

always_ff @(posedge rclk or negedge rrst_n)
  if (!rrst_n) begin
    f_rptr_gray_prev <= '0;
    f_rptr_bin_prev  <= '0;
    f_rd_en_prev     <= 1'b0;
    f_r_prev_valid   <= 1'b0;
  end else begin
    f_rptr_gray_prev <= rptr_gray;
    f_rptr_bin_prev  <= rptr_bin;
    f_rd_en_prev     <= rd_en;
    f_r_prev_valid   <= 1'b1;
  end

// 占用量与指针步进都先收窄到指针位宽再参与比较：DEPTH / 1 是 32 位 int，
// 直接写 (a - b) <= DEPTH 会让两个 ADDR_W+1 位操作数先零扩展到 32 位再相减，
// 回绕后的负差变成巨大无符号数，恒大于 DEPTH。
logic [ADDR_W:0] f_occ_w, f_occ_r;
logic [ADDR_W:0] f_wptr_step, f_rptr_step;
assign f_occ_w = wptr_bin - bin2(wq2_rptr);
assign f_occ_r = bin2(rq2_wptr) - rptr_bin;
assign f_wptr_step = wptr_bin - f_wptr_bin_prev;
assign f_rptr_step = rptr_bin - f_rptr_bin_prev;

// ================= 目标性质（始终开启）=================
// 目标性质：写侧观察到的占用量恒 ≤ DEPTH。指针会回绕，必须用模差而不是无符号比较
always @(posedge wclk) if (wrst_n)
  a_no_overflow: assert (f_occ_w <= OCC_BOUND);

// 读侧：已同步的写指针领先读指针不超过 DEPTH。
always @(posedge rclk) if (rrst_n)
  a_no_underflow: assert (f_occ_r <= DEPTH);

// 读写计数：读出的数量不超过写入的。计数器必须远宽于指针：8 位在 256 次写后回绕，
// PDR 在 step 929 抓到 f_rd_cnt > f_wr_cnt。
logic [31:0] f_wr_cnt, f_rd_cnt;
always_ff @(posedge wclk or negedge wrst_n)
  if (!wrst_n) f_wr_cnt <= '0;
  else if (wr_en) f_wr_cnt <= f_wr_cnt + 1'b1;

always_ff @(posedge rclk or negedge rrst_n)
  if (!rrst_n) f_rd_cnt <= '0;
  else if (rd_en) f_rd_cnt <= f_rd_cnt + 1'b1;

always @(posedge rclk) if (rrst_n)
  a_rd_le_wr: assert (f_rd_cnt <= f_wr_cnt);

// 符号事务：任选一次写，证明它被读出时数据原样
(* anyconst *) logic [ADDR_W:0] f_wtag;
logic [DATA_W-1:0] f_tag_data;
logic              f_tag_taken, f_rd_done;

always_ff @(posedge wclk or negedge wrst_n)
  if (!wrst_n) f_tag_taken <= 1'b0;
  else if (wr_en && (wptr_bin == f_wtag)) f_tag_taken <= 1'b1;

always_ff @(posedge wclk)
  if (wr_en && (wptr_bin == f_wtag)) f_tag_data <= wdata;

always_ff @(posedge rclk or negedge rrst_n)
  if (!rrst_n) f_rd_done <= 1'b0;
  else if (rd_en && (rptr_bin == f_wtag)) f_rd_done <= 1'b1;

always @(posedge rclk)
  if (rrst_n && f_tag_taken && !f_rd_done && rd_en && (rptr_bin == f_wtag))
    a_data_intact: assert (rdata == f_tag_data);

// ================= 辅助引理（NHELPERS 伸缩）=================
always @(posedge wclk) if (wrst_n) begin
  if (NHELPERS >= 1)
    h01_gray_onehot_w: assert (!(f_w_prev_valid && f_wr_en_prev) ||
                               onehot1(wptr_gray ^ f_wptr_gray_prev));
  if (NHELPERS >= 2)
    h02_gray_eq_bin_w: assert (wptr_gray == bin2gray(wptr_bin));
  if (NHELPERS >= 3)
    h03_bin_step_w: assert (!f_w_prev_valid || (f_wptr_step <= 1));
  if (NHELPERS >= 4)
    h04_sync1_w: assert (wq1_rptr == rptr_hist0);
  if (NHELPERS >= 5)
    h05_sync2_w: assert (wq2_rptr == rptr_hist1);
  if (NHELPERS >= 6)
    h06_write_only_when_room: assert (!wr_en || (f_occ_w < DEPTH));
  if (NHELPERS >= 7)
    h07_full_implies_occ_depth: assert (!full || (f_occ_w == DEPTH));
  if (NHELPERS >= 8)
    h08_notfull_implies_room: assert (full || (f_occ_w < DEPTH));
  if (NHELPERS >= 9)
    h09_bin2_roundtrip_w: assert (bin2(wptr_gray) == wptr_bin);
  if (NHELPERS >= 10)
    h10_full_iff_occ_depth: assert (full == (f_occ_w == DEPTH));
end

always @(posedge rclk) if (rrst_n) begin
  if (NHELPERS >= 11)
    h11_gray_onehot_r: assert (!(f_r_prev_valid && f_rd_en_prev) ||
                               onehot1(rptr_gray ^ f_rptr_gray_prev));
  if (NHELPERS >= 12)
    h12_gray_eq_bin_r: assert (rptr_gray == bin2gray(rptr_bin));
  if (NHELPERS >= 13)
    h13_bin_step_r: assert (!f_r_prev_valid || (f_rptr_step <= 1));
  if (NHELPERS >= 14)
    h14_sync1_r: assert (rq1_wptr == wptr_hist0);
  if (NHELPERS >= 15)
    h15_sync2_r: assert (rq2_wptr == wptr_hist1);
  if (NHELPERS >= 16)
    h16_read_only_when_data: assert (!rd_en || (f_occ_r != '0));
  if (NHELPERS >= 17)
    h17_empty_implies_occ_zero: assert (!empty || (bin2(rq2_wptr) == rptr_bin));
  if (NHELPERS >= 18)
    h18_notempty_implies_data: assert (empty || (f_occ_r != '0));
  if (NHELPERS >= 19)
    h19_bin2_roundtrip_r: assert (bin2(rptr_gray) == rptr_bin);
  if (NHELPERS >= 20)
    h20_occ_r_le_depth: assert (f_occ_r <= DEPTH);
end
