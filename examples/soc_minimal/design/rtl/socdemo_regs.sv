// APB3 从口（零等待）：配置寄存器 + SRAM 窗口；窗口访问转成 SRAM cpu 端口的一次握手。
// 语义真源见 design/README.md。
module socdemo_regs (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [31:0] paddr,
  input  logic [31:0] pwdata,
  output logic [31:0] prdata,
  output logic        pready,
  output logic        pslverr,
  // SRAM cpu 端口
  output logic        cpu_valid,
  input  logic        cpu_ready,
  output logic        cpu_we,
  output logic [9:0]  cpu_addr,
  output logic [31:0] cpu_wdata,
  input  logic [31:0] cpu_rdata,
  // DMA 控制与状态
  output logic [31:0] desc_addr,
  output logic        dma_start,
  input  logic        dma_busy,
  input  logic        dma_done,
  input  logic        dma_err,
  output logic        irq
);
  localparam logic [31:0] A_ID      = 32'h0000_0000;
  localparam logic [31:0] A_SCRATCH = 32'h0000_0004;
  localparam logic [31:0] A_DESC    = 32'h0000_0008;
  localparam logic [31:0] A_CTRL    = 32'h0000_000C;
  localparam logic [31:0] A_IRQPEND = 32'h0000_0010;
  localparam logic [31:0] A_STATUS  = 32'h0000_0014;
  localparam logic [31:0] WIN_BASE  = 32'h0000_1000;
  localparam logic [31:0] WIN_LAST  = 32'h0000_1FFC;
  localparam logic [31:0] ID_VALUE  = 32'h534F_4344;

  logic [31:0] scratch;
  logic        irq_en;
  logic        irq_pend;
  logic        st_done;
  logic        st_err;

  logic        access;
  logic        aligned;
  logic        in_reg;
  logic        in_win;

  assign access  = psel && penable;
  assign aligned = (paddr[1:0] == 2'b00);
  assign in_reg  = aligned && (paddr <= A_STATUS);
  assign in_win  = aligned && (paddr >= WIN_BASE) && (paddr <= WIN_LAST);

  assign pready = 1'b1;

  // 只读寄存器写、未映射与未对齐地址回 PSLVERR，错误读回 0
  always_comb begin
    pslverr = 1'b0;
    prdata  = '0;
    if (access) begin
      if (in_reg) begin
        case (paddr)
          A_ID: begin
            prdata = ID_VALUE;
            if (pwrite) pslverr = 1'b1;
          end
          A_SCRATCH: prdata = scratch;
          A_DESC:    prdata = desc_addr;
          A_CTRL:    prdata = {30'b0, irq_en, 1'b0};
          A_IRQPEND: prdata = {31'b0, irq_pend};
          A_STATUS: begin
            prdata = {29'b0, st_err, st_done, dma_busy};
            if (pwrite) pslverr = 1'b1;
          end
          default: pslverr = 1'b1;
        endcase
      end else if (in_win) begin
        prdata = cpu_rdata;
      end else begin
        pslverr = 1'b1;
      end
    end
  end

  assign cpu_valid = access && in_win;
  assign cpu_we    = pwrite;
  assign cpu_addr  = paddr[11:2];
  assign cpu_wdata = pwdata;

  // start 只在 DMA 空闲时生效；busy 期间的 start 写被接受但不启动
  assign dma_start = access && pwrite && (paddr == A_CTRL) && pwdata[0] && !dma_busy;
  assign irq       = irq_pend && irq_en;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      scratch   <= '0;
      desc_addr <= '0;
      irq_en    <= 1'b0;
      irq_pend  <= 1'b0;
      st_done   <= 1'b0;
      st_err    <= 1'b0;
    end else begin
      if (access && pwrite && !pslverr) begin
        case (paddr)
          A_SCRATCH: scratch   <= pwdata;
          A_DESC:    desc_addr <= pwdata;
          A_CTRL:    irq_en    <= pwdata[1];
          A_IRQPEND: if (pwdata[0]) irq_pend <= 1'b0;
          default: ;
        endcase
      end
      if (dma_done) begin
        st_done  <= 1'b1;
        irq_pend <= 1'b1;   // 与同拍 W1C 同时出现时置位优先，不丢中断
      end
      if (dma_err) st_err <= 1'b1;
      // start 清 done / err，让下一条链有干净的完成标志
      if (dma_start) begin
        st_done <= 1'b0;
        st_err  <= 1'b0;
      end
    end
  end
endmodule
