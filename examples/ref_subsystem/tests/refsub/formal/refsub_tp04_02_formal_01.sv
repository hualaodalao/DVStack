// AXI4 数据通道：输入通道握手保持是环境协议（assume），B/R 握手保持是 DUT 责任（assert）；
// B 响应按 AW 接受顺序返回，R 事务的 beat 数必须等于被服务那笔 AR 的 arlen+1。
module refsub_tp04_02_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic [1:0] awid,
  input logic       awvalid,
  input logic       awready,
  input logic       wvalid,
  input logic       wready,
  input logic [1:0] bid,
  input logic       bvalid,
  input logic       bready,
  input logic [1:0] arid,
  input logic [7:0] arlen,
  input logic       arvalid,
  input logic       arready,
  input logic [1:0] rid,
  input logic       rvalid,
  input logic       rready,
  input logic       rlast
);
  // 上一拍的值，用于握手保持检查
  logic started     = 1'b0;
  logic prev_rst_n   = 1'b0;
  logic prev_awvalid = 1'b0;
  logic prev_awready = 1'b0;
  logic prev_wvalid  = 1'b0;
  logic prev_wready  = 1'b0;
  logic prev_bvalid  = 1'b0;
  logic prev_bready  = 1'b0;
  logic prev_arvalid = 1'b0;
  logic prev_arready = 1'b0;
  logic prev_rvalid  = 1'b0;
  logic prev_rready  = 1'b0;

  logic aw_fire, w_fire, b_fire, ar_fire, r_fire, r_last_fire;
  assign aw_fire     = awvalid && awready;
  assign w_fire      = wvalid && wready;
  assign b_fire      = bvalid && bready;
  assign ar_fire     = arvalid && arready;
  assign r_fire      = rvalid && rready;
  assign r_last_fire = r_fire && rlast;

  // 已接受未响应的 AW：aw_q[1:0] 最老；B 只弹队首，所以 shift register 足够
  logic [7:0] aw_q       = '0;
  logic [2:0] aw_cnt     = '0;
  logic [7:0] aw_q_next;
  logic [2:0] aw_tail;

  always_comb begin
    aw_q_next = aw_q;
    aw_tail   = aw_cnt;
    if (b_fire) begin
      aw_q_next = {2'b00, aw_q[7:2]};
      aw_tail   = aw_cnt - 3'd1;
    end
    if (aw_fire && (aw_tail < 3'd4)) aw_q_next[aw_tail*2 +: 2] = awid;
  end

  // 在途 AR：每项 {arid, arlen}，按接受顺序；同 ID 内先到先服务，
  // 所以被服务的一定是队里第一个 id == rid 的表项
  logic [39:0] ar_q       = '0;
  logic [2:0]  ar_cnt     = '0;
  logic [39:0] ar_q_next;
  logic [2:0]  ar_cnt_next;
  logic        ar_removed;
  logic        ar_found;
  logic [7:0]  ar_look_len;

  always_comb begin
    ar_q_next   = '0;
    ar_cnt_next = 3'd0;
    ar_removed  = 1'b0;
    for (int i = 0; i < 4; i++) begin
      if (i < ar_cnt) begin
        if (r_last_fire && !ar_removed && (ar_q[i*10 + 8 +: 2] == rid)) begin
          ar_removed = 1'b1;
        end else begin
          ar_q_next[ar_cnt_next*10 +: 10] = ar_q[i*10 +: 10];
          ar_cnt_next = ar_cnt_next + 3'd1;
        end
      end
    end
    if (ar_fire && (ar_cnt_next < 3'd4)) begin
      ar_q_next[ar_cnt_next*10 +: 10] = {arid, arlen};
      ar_cnt_next = ar_cnt_next + 3'd1;
    end
  end

  always_comb begin
    ar_found    = 1'b0;
    ar_look_len = 8'h00;
    for (int i = 0; i < 4; i++) begin
      if (!ar_found && (i < ar_cnt) && (ar_q[i*10 + 8 +: 2] == rid)) begin
        ar_found    = 1'b1;
        ar_look_len = ar_q[i*10 +: 8];
      end
    end
  end

  // 当前 R 事务：r_beats 是本事务在当前拍之前已经发出的 beat 数
  logic       r_in_txn  = 1'b0;
  logic [8:0] r_beats   = '0;
  logic [7:0] r_exp_len = '0;
  logic [7:0] exp_len;

  assign exp_len = r_in_txn ? r_exp_len : ar_look_len;

  always @(posedge clk) begin
    started      <= 1'b1;
    prev_rst_n   <= rst_n;
    prev_awvalid <= awvalid;
    prev_awready <= awready;
    prev_wvalid  <= wvalid;
    prev_wready  <= wready;
    prev_bvalid  <= bvalid;
    prev_bready  <= bready;
    prev_arvalid <= arvalid;
    prev_arready <= arready;
    prev_rvalid  <= rvalid;
    prev_rready  <= rready;
    // formal 不给初始状态，DUT 触发器可能从任意值起步，先让复位生效一拍
    if (!started) m_reset_first: assume (!rst_n);

    if (!rst_n) begin
      aw_q      <= '0;
      aw_cnt    <= '0;
      ar_q      <= '0;
      ar_cnt    <= '0;
      r_in_txn  <= 1'b0;
      r_beats   <= '0;
      r_exp_len <= '0;
    end else begin
      aw_q   <= aw_q_next;
      aw_cnt <= aw_cnt + (aw_fire ? 3'd1 : 3'd0) - (b_fire ? 3'd1 : 3'd0);
      ar_q   <= ar_q_next;
      ar_cnt <= ar_cnt_next;

      if (rst_n && prev_rst_n) begin
        m_awvalid_hold: assume (!(prev_awvalid && !prev_awready) || awvalid);
        m_wvalid_hold:  assume (!(prev_wvalid && !prev_wready) || wvalid);
        m_arvalid_hold: assume (!(prev_arvalid && !prev_arready) || arvalid);
        a_bvalid_hold:  assert (!(prev_bvalid && !prev_bready) || bvalid);
        a_rvalid_hold:  assert (!(prev_rvalid && !prev_rready) || rvalid);
      end

      if (b_fire) a_bid_aw_order: assert ((aw_cnt != 3'd0) && (bid == aw_q[1:0]));

      if (r_fire) begin
        if (!r_in_txn) begin
          a_rid_outstanding: assert (ar_found);
          r_exp_len <= ar_look_len;
        end
        a_rlast_count: assert (rlast == (r_beats == {1'b0, exp_len}));
        if (rlast) begin
          r_in_txn <= 1'b0;
          r_beats  <= '0;
        end else begin
          r_in_txn <= 1'b1;
          r_beats  <= r_beats + 9'd1;
        end
      end
    end
  end
endmodule
