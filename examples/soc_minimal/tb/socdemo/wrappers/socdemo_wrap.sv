// socdemo wrapper：把 design 的平铺端口映射到接口；只做端口映射，不写行为逻辑。
//   clk_rst_if   时钟复位
//   apb_if       APB3 配置口，DUT 是从口，由 c bridge 驱动（VIP agent 只留 monitor）
//   mem_cpu_if   SRAM cpu 端口观测
//   mem_dma_if   SRAM dma 端口观测
//   irq_if       中断线观测
module socdemo_wrap (
  dvstack_clk_rst_if clk_rst_if,
  dvstack_vip_apb_if apb_if,
  socdemo_mem_if     mem_cpu_if,
  socdemo_mem_if     mem_dma_if,
  socdemo_irq_if     irq_if
);
  socdemo_top_dut u_dut (
    .clk          (clk_rst_if.clk),
    .rst_n        (clk_rst_if.rst_n),
    .psel         (apb_if.psel),
    .penable      (apb_if.penable),
    .pwrite       (apb_if.pwrite),
    .paddr        (apb_if.paddr),
    .pwdata       (apb_if.pwdata),
    .prdata       (apb_if.prdata),
    .pready       (apb_if.pready),
    .pslverr      (apb_if.pslverr),
    .irq          (irq_if.irq),
    .o_cpu_valid  (mem_cpu_if.valid),
    .o_cpu_ready  (mem_cpu_if.ready),
    .o_cpu_we     (mem_cpu_if.we),
    .o_cpu_addr   (mem_cpu_if.addr),
    .o_cpu_wdata  (mem_cpu_if.wdata),
    .o_cpu_rdata  (mem_cpu_if.rdata),
    .o_dma_valid  (mem_dma_if.valid),
    .o_dma_ready  (mem_dma_if.ready),
    .o_dma_we     (mem_dma_if.we),
    .o_dma_addr   (mem_dma_if.addr),
    .o_dma_wdata  (mem_dma_if.wdata),
    .o_dma_rdata  (mem_dma_if.rdata)
  );
endmodule
