// APB3 配置通道：PENABLE 只在 PSEL 之后（环境协议，用 assume 约束），
// 非 access 相 prdata/pslverr 恒为 0，写 SCRATCH 后同地址读回等于最后一次写入值。
module refsub_tp04_01_formal_01 (
  input logic        clk,
  input logic        rst_n,
  input logic [7:0]  paddr,
  input logic        psel,
  input logic        penable,
  input logic        pwrite,
  input logic [31:0] pwdata,
  input logic [31:0] prdata,
  input logic        pready,
  input logic        pslverr
);
  localparam logic [7:0] ADDR_SCRATCH = 8'h04;

  logic        access;
  logic        started    = 1'b0;
  logic        seen_wr    = 1'b0;
  logic [31:0] last_wdata = '0;

  assign access = psel && penable;

  always @(posedge clk) begin
    started <= 1'b1;
    // formal 不给初始状态，DUT 触发器可能从任意值起步，先让复位生效一拍
    if (!started) m_reset_first: assume (!rst_n);

    if (!rst_n) begin
      seen_wr <= 1'b0;
    end else begin
      m_penable_after_psel: assume (!penable || psel);
      a_pready_always:      assert (pready);
      a_idle_no_data:       assert (access || ((prdata == 32'h0) && !pslverr));
      if (access && !pwrite && (paddr == ADDR_SCRATCH) && seen_wr)
        a_scratch_readback: assert (prdata == last_wdata);
      if (access && pwrite && (paddr == ADDR_SCRATCH)) begin
        seen_wr    <= 1'b1;
        last_wdata <= pwdata;
      end
    end
  end
endmodule
