// SoC 观测接口：SRAM 端口握手与中断线，全部由 DUT 驱动，tb 只读。
interface socdemo_mem_if;
  logic        clk;
  logic        rst_n;
  logic        valid;
  logic        ready;
  logic        we;
  logic [9:0]  addr;
  logic [31:0] wdata;
  logic [31:0] rdata;
endinterface

interface socdemo_irq_if;
  logic clk;
  logic rst_n;
  logic irq;
endinterface
