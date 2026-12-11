// 异步 FIFO：格雷码指针 + 两侧 ready/valid 握手，FWFT 读。
module async_fifo #(
  parameter int ADDR_W = 4,
  parameter int DATA_W = 32
)(
  input  logic              wclk,
  input  logic              wrst_n,
  input  logic              wvalid,
  output logic              wready,
  input  logic [DATA_W-1:0] wdata,

  input  logic              rclk,
  input  logic              rrst_n,
  input  logic              rvalid,
  output logic              rready,
  output logic [DATA_W-1:0] rdata
);
  localparam int DEPTH = 1 << ADDR_W;

  logic [DATA_W-1:0] mem [DEPTH];

  // ---------------- 写时钟域 ----------------
  logic [ADDR_W:0] wptr_bin, wptr_gray, wptr_bin_n, wptr_gray_n;
  logic [ADDR_W:0] wq1_rptr, wq2_rptr;
  logic            full, wr_en;

  assign wready      = ~full;
  assign wr_en       = wvalid & wready;
  assign wptr_bin_n  = wr_en ? (wptr_bin + 1'b1) : wptr_bin;
  assign wptr_gray_n = (wptr_bin_n >> 1) ^ wptr_bin_n;

`ifdef SPIKE_BUG_FULL
  // 变异：full 判据只取反最高 1 位（正确做法是取反最高 2 位）→ 满到 DEPTH 时不置位，可溢出
  assign full = (wptr_gray == {~wq2_rptr[ADDR_W], wq2_rptr[ADDR_W-1:0]});
`else
  assign full = (wptr_gray == {~wq2_rptr[ADDR_W:ADDR_W-1], wq2_rptr[ADDR_W-2:0]});
`endif

  always_ff @(posedge wclk or negedge wrst_n)
    if (!wrst_n) begin
      wptr_bin  <= '0;
      wptr_gray <= '0;
      wq1_rptr  <= '0;
      wq2_rptr  <= '0;
    end else begin
      wptr_bin  <= wptr_bin_n;
      wptr_gray <= wptr_gray_n;
      wq1_rptr  <= rptr_gray;
      wq2_rptr  <= wq1_rptr;
    end

  always_ff @(posedge wclk)
    if (wr_en) mem[wptr_bin[ADDR_W-1:0]] <= wdata;

  // ---------------- 读时钟域 ----------------
  logic [ADDR_W:0] rptr_bin, rptr_gray, rptr_bin_n, rptr_gray_n;
  logic [ADDR_W:0] rq1_wptr, rq2_wptr;
  logic            empty, rd_en;

  assign rready      = ~empty;
  assign rd_en       = rvalid & rready;
  assign rptr_bin_n  = rd_en ? (rptr_bin + 1'b1) : rptr_bin;
  assign rptr_gray_n = (rptr_bin_n >> 1) ^ rptr_bin_n;
  assign empty       = (rptr_gray == rq2_wptr);

  always_ff @(posedge rclk or negedge rrst_n)
    if (!rrst_n) begin
      rptr_bin  <= '0;
      rptr_gray <= '0;
      rq1_wptr  <= '0;
      rq2_wptr  <= '0;
    end else begin
      rptr_bin  <= rptr_bin_n;
      rptr_gray <= rptr_gray_n;
      rq1_wptr  <= wptr_gray;
      rq2_wptr  <= rq1_wptr;
    end

  assign rdata = mem[rptr_bin[ADDR_W-1:0]];

`ifdef FORMAL
  `include "async_fifo_props.svh"
`endif
endmodule
