// vipdemo testbench 顶层：只做时钟/复位、DUT 例化与 vif 分发；流程全部由 dvstack_base_test 固化。
module vipdemo_top;
  import uvm_pkg::*;
  import dvstack_pkg::*;

  dvstack_clk_rst_if clk_rst_if ();
  dvstack_vip_apb_if apb_if ();
  dvstack_vip_axi_if vip_m_if ();   // VIP master → DUT AXI4 从口
  dvstack_vip_axi_if vip_s_if ();   // DUT AXI4 主口 → VIP slave

  assign apb_if.clk     = clk_rst_if.clk;
  assign apb_if.rst_n   = clk_rst_if.rst_n;
  assign vip_m_if.clk   = clk_rst_if.clk;
  assign vip_m_if.rst_n = clk_rst_if.rst_n;
  assign vip_s_if.clk   = clk_rst_if.clk;
  assign vip_s_if.rst_n = clk_rst_if.rst_n;

  vipdemo_wrap u_wrap (
    .clk_rst_if(clk_rst_if),
    .apb_if    (apb_if),
    .vip_m_if  (vip_m_if),
    .vip_s_if  (vip_s_if)
  );

  initial begin
    // config_db 只允许精确 scope（uvm_test_top），key 与 test 中 build_env() 一致
    uvm_config_db #(virtual dvstack_clk_rst_if)::set(null, "uvm_test_top", "clk_rst_vif", clk_rst_if);
    uvm_config_db #(virtual dvstack_vip_apb_if)::set(null, "uvm_test_top", "apb_vif", apb_if);
    uvm_config_db #(virtual dvstack_vip_axi_if)::set(null, "uvm_test_top", "vip_m_vif", vip_m_if);
    uvm_config_db #(virtual dvstack_vip_axi_if)::set(null, "uvm_test_top", "vip_s_vif", vip_s_if);
    run_test();
  end
endmodule
