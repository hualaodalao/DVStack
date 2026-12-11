// AXI4 从口 + 内部 RAM：AW/W/AR 各自 4 深请求队列，响应按接受顺序发出（每 ID 天然保序）。
// 支持 INCR/FIXED；WRAP 与越界地址回 SLVERR 且不改内存。
module vipdemo_axi_ram (
  input  logic        clk,
  input  logic        rst_n,
  input  logic [3:0]  awid,
  input  logic [31:0] awaddr,
  input  logic [7:0]  awlen,
  input  logic [2:0]  awsize,
  input  logic [1:0]  awburst,
  input  logic        awvalid,
  output logic        awready,
  input  logic [31:0] wdata,
  input  logic [3:0]  wstrb,
  input  logic        wlast,
  input  logic        wvalid,
  output logic        wready,
  output logic [3:0]  bid,
  output logic [1:0]  bresp,
  output logic        bvalid,
  input  logic        bready,
  input  logic [3:0]  arid,
  input  logic [31:0] araddr,
  input  logic [7:0]  arlen,
  input  logic [2:0]  arsize,
  input  logic [1:0]  arburst,
  input  logic        arvalid,
  output logic        arready,
  output logic [3:0]  rid,
  output logic [31:0] rdata,
  output logic [1:0]  rresp,
  output logic        rlast,
  output logic        rvalid,
  input  logic        rready
);
  localparam logic [1:0]  BURST_FIXED = 2'b00;
  localparam logic [1:0]  BURST_WRAP  = 2'b10;
  localparam logic [1:0]  RESP_SLVERR = 2'b10;
  localparam logic [31:0] RAM_BYTES   = 32'h0000_4000;  // 4096 字
  localparam int unsigned RAM_WORDS   = 4096;
  localparam int unsigned QDEPTH      = 4;

  typedef struct packed {
    logic [3:0]  id;
    logic [31:0] addr;
    logic [7:0]  len;
    logic [2:0]  size;
    logic [1:0]  burst;
    logic [8:0]  beat;
    logic        err;
  } req_t;

  logic [31:0] ram [RAM_WORDS];
  req_t        aw_q [QDEPTH];
  req_t        b_q  [QDEPTH];
  req_t        ar_q [QDEPTH];

  logic [1:0] aw_head, aw_tail;
  logic [1:0] b_head,  b_tail;
  logic [1:0] ar_head, ar_tail;
  logic [2:0] aw_cnt,  b_cnt, ar_cnt;

  function automatic logic [31:0] beat_addr(input req_t r);
    if (r.burst == BURST_FIXED) return r.addr;
    return r.addr + (32'(r.beat) << r.size);
  endfunction

  function automatic logic in_range(input logic [31:0] addr);
    return addr < RAM_BYTES;
  endfunction

  logic aw_push, aw_pop, b_push, b_pop, ar_push, ar_pop;

  assign awready = (aw_cnt != 3'd4);
  assign wready  = (aw_cnt != 3'd0);
  assign arready = (ar_cnt != 3'd4);

  assign aw_push = awvalid && awready;
  assign aw_pop  = wvalid && wready && wlast;
  assign b_push  = aw_pop;
  assign b_pop   = bvalid && bready;
  assign ar_push = arvalid && arready;
  assign ar_pop  = rvalid && rready && rlast;

  assign bvalid = (b_cnt != 3'd0);
  assign bid    = b_q[b_head].id;
  assign bresp  = b_q[b_head].err ? RESP_SLVERR : 2'b00;

  logic [31:0] w_addr;
  logic        w_bad;
  assign w_addr = beat_addr(aw_q[aw_head]);
  assign w_bad  = (aw_q[aw_head].burst == BURST_WRAP) || !in_range(w_addr);

  logic [31:0] r_addr;
  always_comb begin
    rvalid = 1'b0;
    rid    = '0;
    rdata  = '0;
    rresp  = 2'b00;
    rlast  = 1'b0;
    r_addr = '0;
    if (ar_cnt != 3'd0) begin
      r_addr = beat_addr(ar_q[ar_head]);
      rvalid = 1'b1;
      rid    = ar_q[ar_head].id;
      rdata  = ar_q[ar_head].err ? '0 : ram[r_addr[13:2]];
      rresp  = ar_q[ar_head].err ? RESP_SLVERR : 2'b00;
      rlast  = (ar_q[ar_head].beat == {1'b0, ar_q[ar_head].len});
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      aw_head <= '0;
      aw_tail <= '0;
      aw_cnt  <= '0;
      b_head  <= '0;
      b_tail  <= '0;
      b_cnt   <= '0;
      ar_head <= '0;
      ar_tail <= '0;
      ar_cnt  <= '0;
    end else begin
      aw_cnt <= aw_cnt + 3'(aw_push) - 3'(aw_pop);
      b_cnt  <= b_cnt  + 3'(b_push)  - 3'(b_pop);
      ar_cnt <= ar_cnt + 3'(ar_push) - 3'(ar_pop);

      if (aw_push) begin
        aw_q[aw_tail].id    <= awid;
        aw_q[aw_tail].addr  <= awaddr;
        aw_q[aw_tail].len   <= awlen;
        aw_q[aw_tail].size  <= awsize;
        aw_q[aw_tail].burst <= awburst;
        aw_q[aw_tail].beat  <= '0;
        aw_q[aw_tail].err   <= (awburst == BURST_WRAP) || !in_range(awaddr);
        aw_tail <= aw_tail + 2'd1;
      end

      if (wvalid && wready) begin
        if (!w_bad)
          for (int b = 0; b < 4; b++)
            if (wstrb[b]) ram[w_addr[13:2]][b*8 +: 8] <= wdata[b*8 +: 8];
        if (wlast) begin
          b_q[b_tail].id    <= aw_q[aw_head].id;
          b_q[b_tail].addr  <= '0;
          b_q[b_tail].len   <= '0;
          b_q[b_tail].size  <= '0;
          b_q[b_tail].burst <= '0;
          b_q[b_tail].beat  <= '0;
          b_q[b_tail].err   <= aw_q[aw_head].err | w_bad;
          b_tail  <= b_tail + 2'd1;
          aw_head <= aw_head + 2'd1;
        end else begin
          aw_q[aw_head].beat <= aw_q[aw_head].beat + 9'd1;
          if (w_bad) aw_q[aw_head].err <= 1'b1;
        end
      end

      if (b_pop) b_head <= b_head + 2'd1;

      if (ar_push) begin
        ar_q[ar_tail].id    <= arid;
        ar_q[ar_tail].addr  <= araddr;
        ar_q[ar_tail].len   <= arlen;
        ar_q[ar_tail].size  <= arsize;
        ar_q[ar_tail].burst <= arburst;
        ar_q[ar_tail].beat  <= '0;
        ar_q[ar_tail].err   <= (arburst == BURST_WRAP) || !in_range(araddr) ||
                              ((arburst != BURST_FIXED) &&
                               !in_range(araddr + (32'(arlen) << arsize)));
        ar_tail <= ar_tail + 2'd1;
      end

      if (rvalid && rready) begin
        if (rlast) ar_head <= ar_head + 2'd1;
        else       ar_q[ar_head].beat <= ar_q[ar_head].beat + 9'd1;
      end
    end
  end
endmodule
