// socdemo 顶层：APB3 从口 + 双端口 SRAM + 描述符链 DMA + 中断输出。
// 观测点（两个 SRAM 端口的握手信号）走顶层输出端口，tb 不用层次引用。
module socdemo_top_dut (
  input  logic        clk,
  input  logic        rst_n,
  // APB3
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [31:0] paddr,
  input  logic [31:0] pwdata,
  output logic [31:0] prdata,
  output logic        pready,
  output logic        pslverr,
  // 中断
  output logic        irq,
  // 观测：SRAM cpu 端口
  output logic        o_cpu_valid,
  output logic        o_cpu_ready,
  output logic        o_cpu_we,
  output logic [9:0]  o_cpu_addr,
  output logic [31:0] o_cpu_wdata,
  output logic [31:0] o_cpu_rdata,
  // 观测：SRAM dma 端口
  output logic        o_dma_valid,
  output logic        o_dma_ready,
  output logic        o_dma_we,
  output logic [9:0]  o_dma_addr,
  output logic [31:0] o_dma_wdata,
  output logic [31:0] o_dma_rdata
);
  logic        cpu_valid;
  logic        cpu_ready;
  logic        cpu_we;
  logic [9:0]  cpu_addr;
  logic [31:0] cpu_wdata;
  logic [31:0] cpu_rdata;
  logic        dma_valid;
  logic        dma_ready;
  logic        dma_we;
  logic [9:0]  dma_addr;
  logic [31:0] dma_wdata;
  logic [31:0] dma_rdata;
  logic [31:0] desc_addr;
  logic        dma_start;
  logic        dma_busy;
  logic        dma_done;
  logic        dma_err;

  socdemo_sram #(.WORDS(1024)) u_sram (
    .clk       (clk),
    .rst_n     (rst_n),
    .cpu_valid (cpu_valid),
    .cpu_ready (cpu_ready),
    .cpu_we    (cpu_we),
    .cpu_addr  (cpu_addr),
    .cpu_wdata (cpu_wdata),
    .cpu_rdata (cpu_rdata),
    .dma_valid (dma_valid),
    .dma_ready (dma_ready),
    .dma_we    (dma_we),
    .dma_addr  (dma_addr),
    .dma_wdata (dma_wdata),
    .dma_rdata (dma_rdata)
  );

  socdemo_regs u_regs (
    .clk       (clk),
    .rst_n     (rst_n),
    .psel      (psel),
    .penable   (penable),
    .pwrite    (pwrite),
    .paddr     (paddr),
    .pwdata    (pwdata),
    .prdata    (prdata),
    .pready    (pready),
    .pslverr   (pslverr),
    .cpu_valid (cpu_valid),
    .cpu_ready (cpu_ready),
    .cpu_we    (cpu_we),
    .cpu_addr  (cpu_addr),
    .cpu_wdata (cpu_wdata),
    .cpu_rdata (cpu_rdata),
    .desc_addr (desc_addr),
    .dma_start (dma_start),
    .dma_busy  (dma_busy),
    .dma_done  (dma_done),
    .dma_err   (dma_err),
    .irq       (irq)
  );

  socdemo_dma u_dma (
    .clk       (clk),
    .rst_n     (rst_n),
    .start     (dma_start),
    .desc_addr (desc_addr),
    .busy      (dma_busy),
    .done      (dma_done),
    .err       (dma_err),
    .dma_valid (dma_valid),
    .dma_ready (dma_ready),
    .dma_we    (dma_we),
    .dma_addr  (dma_addr),
    .dma_wdata (dma_wdata),
    .dma_rdata (dma_rdata)
  );

  assign o_cpu_valid = cpu_valid;
  assign o_cpu_ready = cpu_ready;
  assign o_cpu_we    = cpu_we;
  assign o_cpu_addr  = cpu_addr;
  assign o_cpu_wdata = cpu_wdata;
  assign o_cpu_rdata = cpu_rdata;
  assign o_dma_valid = dma_valid;
  assign o_dma_ready = dma_ready;
  assign o_dma_we    = dma_we;
  assign o_dma_addr  = dma_addr;
  assign o_dma_wdata = dma_wdata;
  assign o_dma_rdata = dma_rdata;
endmodule
