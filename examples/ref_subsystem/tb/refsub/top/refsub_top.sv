// refsub testbench 顶层：只做时钟/复位、DUT 例化与 vif 分发；流程全部由 dvstack_base_test 固化。
// 参数链：tb config params: → -G 覆盖本模块 parameter → refsub_wrap → refsub_subsys。
// 实际 parameter 值经 config_db 下发，env 的影子模型按同一组值建模。
module refsub_top #(
  parameter int AW      = 8,
  parameter int DW      = 32,
  parameter int DEPTH   = 8,
  parameter int MAX_LEN = 8,
  parameter int IDW     = 2,
  parameter int MAX_OUT = 4,
  parameter int AXAW    = 8
);
  import uvm_pkg::*;
  import dvstack_pkg::*;

  dvstack_clk_rst_if clk_rst_if ();
  refsub_apb_if      apb_if ();
  refsub_axi_if      axi_if ();
  assign apb_if.clk = clk_rst_if.clk;
  assign axi_if.clk = clk_rst_if.clk;

  refsub_wrap #(
    .AW     (AW),
    .DW     (DW),
    .DEPTH  (DEPTH),
    .MAX_LEN(MAX_LEN),
    .IDW    (IDW),
    .MAX_OUT(MAX_OUT),
    .AXAW   (AXAW)
  ) u_wrap (
    .clk_rst_if(clk_rst_if),
    .apb_if    (apb_if),
    .axi_if    (axi_if)
  );

  initial begin
    $display("refsub_top: AW=%0d DW=%0d DEPTH=%0d MAX_LEN=%0d IDW=%0d MAX_OUT=%0d AXAW=%0d",
             AW, DW, DEPTH, MAX_LEN, IDW, MAX_OUT, AXAW);
    // config_db 只允许精确 scope（uvm_test_top），key 与 test 中 build_env() 一致
    uvm_config_db #(virtual dvstack_clk_rst_if)::set(null, "uvm_test_top", "clk_rst_vif", clk_rst_if);
    uvm_config_db #(virtual refsub_apb_if)::set(null, "uvm_test_top", "apb_vif", apb_if);
    uvm_config_db #(virtual refsub_axi_if)::set(null, "uvm_test_top", "axi_vif", axi_if);
    uvm_config_db #(int)::set(null, "uvm_test_top", "fifo_depth", DEPTH);
    uvm_config_db #(int)::set(null, "uvm_test_top", "max_len", MAX_LEN);
    uvm_config_db #(int)::set(null, "uvm_test_top", "id_width", IDW);
    uvm_config_db #(int)::set(null, "uvm_test_top", "max_out", MAX_OUT);
    run_test();
  end
endmodule
