// socdemo testbench 顶层：只做时钟/复位、DUT 例化与 vif 分发；流程全部由 dvstack_base_test 固化。
module socdemo_top;
  import uvm_pkg::*;
  import dvstack_pkg::*;

  dvstack_clk_rst_if clk_rst_if ();
  dvstack_vip_apb_if apb_if ();
  socdemo_mem_if     mem_cpu_if ();
  socdemo_mem_if     mem_dma_if ();
  socdemo_irq_if     irq_if ();

  assign apb_if.clk     = clk_rst_if.clk;
  assign apb_if.rst_n   = clk_rst_if.rst_n;
  assign mem_cpu_if.clk = clk_rst_if.clk;
  assign mem_cpu_if.rst_n = clk_rst_if.rst_n;
  assign mem_dma_if.clk = clk_rst_if.clk;
  assign mem_dma_if.rst_n = clk_rst_if.rst_n;
  assign irq_if.clk     = clk_rst_if.clk;
  assign irq_if.rst_n   = clk_rst_if.rst_n;

  socdemo_wrap u_wrap (
    .clk_rst_if (clk_rst_if),
    .apb_if     (apb_if),
    .mem_cpu_if (mem_cpu_if),
    .mem_dma_if (mem_dma_if),
    .irq_if     (irq_if)
  );

  initial begin
    // config_db 只允许精确 scope（uvm_test_top），key 与 test 中 build_env() 一致
    uvm_config_db #(virtual dvstack_clk_rst_if)::set(null, "uvm_test_top", "clk_rst_vif", clk_rst_if);
    uvm_config_db #(virtual dvstack_vip_apb_if)::set(null, "uvm_test_top", "apb_vif", apb_if);
    uvm_config_db #(virtual socdemo_mem_if)::set(null, "uvm_test_top", "mem_cpu_vif", mem_cpu_if);
    uvm_config_db #(virtual socdemo_mem_if)::set(null, "uvm_test_top", "mem_dma_vif", mem_dma_if);
    uvm_config_db #(virtual socdemo_irq_if)::set(null, "uvm_test_top", "irq_vif", irq_if);
    run_test();
  end
endmodule
