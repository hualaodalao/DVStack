// AXI4 从口 + 同步 FIFO：多 ID、outstanding、读通道跨 ID 乱序完成（不做 beat 级交织）。
// 写响应按 AW 接受顺序发出：AXI4 的 W 数据顺序等于 AW 顺序，写完成顺序因此固定。
// 非法事务（len > MAX_LEN、size != 4B、burst != INCR、地址越界或未对齐）不执行，响应回 SLVERR。
module refsub_axi_fifo #(
  parameter int DW      = 32,
  parameter int DEPTH   = 8,
  parameter int MAX_LEN = 8,
  parameter int IDW     = 2,
  parameter int MAX_OUT = 4,
  parameter int AXAW    = 8
) (
  input  logic            clk,
  input  logic            rst_n,
  // 写地址通道
  input  logic [IDW-1:0]  awid,
  input  logic [AXAW-1:0] awaddr,
  input  logic [7:0]      awlen,
  input  logic [2:0]      awsize,
  input  logic [1:0]      awburst,
  input  logic            awvalid,
  output logic            awready,
  // 写数据通道
  input  logic [DW-1:0]   wdata,
  input  logic [DW/8-1:0] wstrb,
  input  logic            wlast,
  input  logic            wvalid,
  output logic            wready,
  // 写响应通道
  output logic [IDW-1:0]  bid,
  output logic [1:0]      bresp,
  output logic            bvalid,
  input  logic            bready,
  // 读地址通道
  input  logic [IDW-1:0]  arid,
  input  logic [AXAW-1:0] araddr,
  input  logic [7:0]      arlen,
  input  logic [2:0]      arsize,
  input  logic [1:0]      arburst,
  input  logic            arvalid,
  output logic            arready,
  // 读数据通道
  output logic [IDW-1:0]  rid,
  output logic [DW-1:0]   rdata,
  output logic [1:0]      rresp,
  output logic            rlast,
  output logic            rvalid,
  input  logic            rready,
  // 控制与状态
  input  logic            flush,
  output logic            fifo_empty,
  output logic            fifo_full,
  output logic [7:0]      fifo_count
);
  localparam int NID   = 1 << IDW;
  localparam int FPTRW = $clog2(DEPTH);
  localparam int FCNTW = $clog2(DEPTH + 1);
  localparam int OPTRW = $clog2(MAX_OUT);
  localparam int OCNTW = $clog2(MAX_OUT + 1);
  localparam int BEATW = 9;
  localparam int RIDXW = IDW + OPTRW;

  localparam logic [1:0] RESP_OKAY   = 2'b00;
  localparam logic [1:0] RESP_SLVERR = 2'b10;
  localparam logic [2:0] SIZE_4B     = 3'd2;
  localparam logic [1:0] BURST_INCR  = 2'b01;

  localparam logic [FCNTW-1:0] DEPTH_CNT   = DEPTH;
  localparam logic [OCNTW-1:0] MAX_OUT_CNT = MAX_OUT;
  localparam logic [7:0]       MAX_LEN_8   = MAX_LEN;
  localparam logic [BEATW-1:0] BEAT_ONE    = 1;

  function automatic logic [OPTRW-1:0] next_optr(input logic [OPTRW-1:0] p);
    if (p == MAX_OUT - 1) next_optr = '0;
    else next_optr = p + 1'b1;
  endfunction

  function automatic logic [FPTRW-1:0] next_fptr(input logic [FPTRW-1:0] p);
    if (p == DEPTH - 1) next_fptr = '0;
    else next_fptr = p + 1'b1;
  endfunction

  // ---------------- 数据 FIFO ----------------
  logic [DW-1:0]    mem [0:DEPTH-1];
  logic [FPTRW-1:0] f_wr_ptr;
  logic [FPTRW-1:0] f_rd_ptr;
  logic [FCNTW-1:0] f_count;

  assign fifo_empty = (f_count == '0);
  assign fifo_full  = (f_count == DEPTH_CNT);
  assign fifo_count = f_count;

  // ---------------- 写事务队列（全局按 AW 顺序）----------------
  logic [IDW-1:0]   wq_id    [0:MAX_OUT-1];
  logic [7:0]       wq_len   [0:MAX_OUT-1];
  logic [BEATW-1:0] wq_beats [0:MAX_OUT-1];
  logic             wq_legal [0:MAX_OUT-1];
  logic             wq_err   [0:MAX_OUT-1];
  logic             wq_done  [0:MAX_OUT-1];
  logic [OPTRW-1:0] wq_wr_ptr;
  logic [OPTRW-1:0] wq_b_ptr;
  logic [OPTRW-1:0] wq_d_ptr;
  logic [OCNTW-1:0] wq_cnt;
  logic [OCNTW-1:0] wq_data_cnt;

  assign awready = (wq_cnt < MAX_OUT_CNT);
  wire aw_fire  = awvalid && awready;
  wire aw_legal = (awlen <= MAX_LEN_8) && (awsize == SIZE_4B) && (awburst == BURST_INCR) &&
                  (awaddr[AXAW-1:4] == '0) && (awaddr[1:0] == 2'b00);

  assign wready = (wq_data_cnt != '0);
  wire w_fire       = wvalid && wready;
  wire w_strb_full  = (&wstrb);
  wire w_head_legal = wq_legal[wq_d_ptr];
  wire w_push_ok    = w_head_legal && w_strb_full && !fifo_full && !flush;
  wire w_beat_err   = w_head_legal && (!w_strb_full || fifo_full || flush);
  wire w_complete   = wlast || (wq_beats[wq_d_ptr] == {1'b0, wq_len[wq_d_ptr]});

  assign bvalid = (wq_cnt != '0) && wq_done[wq_b_ptr];
  assign bid    = wq_id[wq_b_ptr];
  assign bresp  = wq_err[wq_b_ptr] ? RESP_SLVERR : RESP_OKAY;
  wire b_fire = bvalid && bready;

  // ---------------- 读事务队列（per-ID）----------------
  logic [7:0]       rq_len   [0:NID*MAX_OUT-1];
  logic             rq_legal [0:NID*MAX_OUT-1];
  logic [OPTRW-1:0] rq_wr_ptr [0:NID-1];
  logic [OPTRW-1:0] rq_rd_ptr [0:NID-1];
  logic [OCNTW-1:0] rq_cnt    [0:NID-1];
  logic [OCNTW-1:0] rq_total;

  assign arready = (rq_total < MAX_OUT_CNT);
  wire ar_fire  = arvalid && arready;
  wire ar_legal = (arlen <= MAX_LEN_8) && (arsize == SIZE_4B) && (arburst == BURST_INCR) &&
                  (araddr[AXAW-1:4] == '0) && (araddr[1:0] == 2'b00);
  wire [RIDXW-1:0] ar_idx = {arid, rq_wr_ptr[arid]};

  // ---------------- 读通道仲裁与发送 ----------------
  logic             r_active;
  logic [IDW-1:0]   r_cur_id;
  logic [BEATW-1:0] r_beats_left;
  logic             r_cur_legal;
  logic [IDW-1:0]   rr_ptr;

  logic [IDW-1:0] sel_id;
  logic           sel_found;
  logic [IDW-1:0] cand;
  integer         i;

  // 轮询：从 rr_ptr 开始找第一个有在途读事务的 ID，选中后 rr_ptr 指向它的下一个 ID
  always_comb begin
    sel_found = 1'b0;
    sel_id    = '0;
    for (i = 0; i < NID; i = i + 1) begin
      cand = rr_ptr + i;
      if (!sel_found && (rq_cnt[cand] != '0)) begin
        sel_found = 1'b1;
        sel_id    = cand;
      end
    end
  end

  wire [RIDXW-1:0] sel_idx = {sel_id, rq_rd_ptr[sel_id]};

  assign rvalid = r_active;
  assign rid    = r_cur_id;
  assign rlast  = r_active && (r_beats_left == BEAT_ONE);

  wire r_fire     = rvalid && rready;
  wire r_pop_ok   = r_cur_legal && !flush && !fifo_empty;
  wire r_beat_err = !r_cur_legal || flush || fifo_empty;
  wire r_last_beat = r_fire && (r_beats_left == BEAT_ONE);

  assign rdata = (r_active && r_pop_ok) ? mem[f_rd_ptr] : '0;
  assign rresp = (r_active && r_beat_err) ? RESP_SLVERR : RESP_OKAY;

  wire same_id = (arid == r_cur_id);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (int k = 0; k < DEPTH; k++) mem[k] <= '0;
      f_wr_ptr <= '0;
      f_rd_ptr <= '0;
      f_count  <= '0;
      for (int k = 0; k < MAX_OUT; k++) begin
        wq_id[k]    <= '0;
        wq_len[k]   <= '0;
        wq_beats[k] <= '0;
        wq_legal[k] <= 1'b0;
        wq_err[k]   <= 1'b0;
        wq_done[k]  <= 1'b0;
      end
      wq_wr_ptr   <= '0;
      wq_b_ptr    <= '0;
      wq_d_ptr    <= '0;
      wq_cnt      <= '0;
      wq_data_cnt <= '0;
      for (int k = 0; k < NID*MAX_OUT; k++) begin
        rq_len[k]   <= '0;
        rq_legal[k] <= 1'b0;
      end
      for (int k = 0; k < NID; k++) begin
        rq_wr_ptr[k] <= '0;
        rq_rd_ptr[k] <= '0;
        rq_cnt[k]    <= '0;
      end
      rq_total    <= '0;
      r_active    <= 1'b0;
      r_cur_id    <= '0;
      r_beats_left <= '0;
      r_cur_legal <= 1'b0;
      rr_ptr      <= '0;
    end else begin
      // ---- 数据 FIFO：flush 优先，flush 当拍的读写 beat 都不产生副作用 ----
      if (flush) begin
        f_wr_ptr <= '0;
        f_rd_ptr <= '0;
        f_count  <= '0;
      end else begin
        if (w_fire && w_push_ok) begin
          mem[f_wr_ptr] <= wdata;
          f_wr_ptr      <= next_fptr(f_wr_ptr);
        end
        if (r_fire && r_pop_ok) f_rd_ptr <= next_fptr(f_rd_ptr);
        case ({(w_fire && w_push_ok), (r_fire && r_pop_ok)})
          2'b10:   f_count <= f_count + 1'b1;
          2'b01:   f_count <= f_count - 1'b1;
          default: f_count <= f_count;
        endcase
      end

      // ---- 写事务队列 ----
      if (aw_fire) begin
        wq_id[wq_wr_ptr]    <= awid;
        wq_len[wq_wr_ptr]   <= awlen;
        wq_beats[wq_wr_ptr] <= '0;
        wq_legal[wq_wr_ptr] <= aw_legal;
        wq_err[wq_wr_ptr]   <= !aw_legal;
        wq_done[wq_wr_ptr]  <= 1'b0;
        wq_wr_ptr           <= next_optr(wq_wr_ptr);
      end
      if (w_fire) begin
        wq_beats[wq_d_ptr] <= wq_beats[wq_d_ptr] + 1'b1;
        if (w_beat_err) wq_err[wq_d_ptr] <= 1'b1;
        if (w_complete) begin
          wq_done[wq_d_ptr] <= 1'b1;
          wq_d_ptr          <= next_optr(wq_d_ptr);
        end
      end
      if (b_fire) wq_b_ptr <= next_optr(wq_b_ptr);

      wq_cnt      <= wq_cnt + aw_fire - b_fire;
      wq_data_cnt <= wq_data_cnt + aw_fire - (w_fire && w_complete);

      // ---- 读事务队列 ----
      if (ar_fire) begin
        rq_len[ar_idx]   <= arlen;
        rq_legal[ar_idx] <= ar_legal;
        rq_wr_ptr[arid]  <= next_optr(rq_wr_ptr[arid]);
      end
      if (r_last_beat) rq_rd_ptr[r_cur_id] <= next_optr(rq_rd_ptr[r_cur_id]);

      // AR 与 R 末拍同拍时两个 ID 的计数要各自更新，只有同 ID 才互相抵消
      if (ar_fire && r_last_beat && same_id) begin
        rq_cnt[arid] <= rq_cnt[arid];
      end else begin
        if (ar_fire)     rq_cnt[arid]     <= rq_cnt[arid] + 1'b1;
        if (r_last_beat) rq_cnt[r_cur_id] <= rq_cnt[r_cur_id] - 1'b1;
      end

      rq_total <= rq_total + ar_fire - r_last_beat;

      // ---- 读通道：空闲时选中下一个 ID，选中后连续发完整个事务 ----
      if (!r_active) begin
        if (sel_found) begin
          r_active     <= 1'b1;
          r_cur_id     <= sel_id;
          r_cur_legal  <= rq_legal[sel_idx];
          r_beats_left <= {1'b0, rq_len[sel_idx]} + BEAT_ONE;
          rr_ptr       <= sel_id + 1'b1;
        end
      end else if (r_fire) begin
        if (r_beats_left == BEAT_ONE) r_active <= 1'b0;
        else r_beats_left <= r_beats_left - 1'b1;
      end
    end
  end
endmodule
