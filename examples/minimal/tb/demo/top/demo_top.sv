// testbench 顶层：clk/rst 由 dvstack 接口生成，DUT 由 wrapper 接入；virtual interface 经 config_db 下发
// 参数链：tb config params: → -G 覆盖本模块 parameter → demo_wrap → demo_reg_slave
module demo_top #(
  parameter int WIDTH = 8,
  parameter int DEPTH = 8
);
  import uvm_pkg::*;
  import dvstack_pkg::*;

  dvstack_clk_rst_if clk_rst_if();
  demo_if dif();
  assign dif.clk = clk_rst_if.clk;

  demo_wrap #(
    .WIDTH(WIDTH),
    .DEPTH(DEPTH)
  ) u_wrap (
    .clk_rst_if(clk_rst_if),
    .dif      (dif)
  );

  initial begin
    // 顶层 parameter 实际取值，供参数链核对
    $display("demo_top: WIDTH=%0d DEPTH=%0d", WIDTH, DEPTH);
    uvm_config_db #(virtual dvstack_clk_rst_if)::set(null, "uvm_test_top", "clk_rst_vif", clk_rst_if);
    uvm_config_db #(virtual demo_if)::set(null, "uvm_test_top", "vif", dif);
    run_test();
  end
endmodule
