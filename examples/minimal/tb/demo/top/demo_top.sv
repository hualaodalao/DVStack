// testbench 顶层：clk/rst 由 dvstack 接口生成，DUT 由 wrapper 接入；virtual interface 经 config_db 下发
module demo_top;
  import uvm_pkg::*;
  import dvstack_pkg::*;

  dvstack_clk_rst_if clk_rst_if();
  demo_if dif();
  assign dif.clk = clk_rst_if.clk;

  demo_reg_slave #(.WIDTH(8), .DEPTH(8)) u_dut (
    .clk   (clk_rst_if.clk),
    .rst_n (clk_rst_if.rst_n),
    .wr    (dif.wr),
    .addr  (dif.addr),
    .wdata (dif.wdata),
    .rdata (dif.rdata)
  );

  initial begin
    uvm_config_db #(virtual dvstack_clk_rst_if)::set(null, "uvm_test_top", "clk_rst_vif", clk_rst_if);
    uvm_config_db #(virtual demo_if)::set(null, "uvm_test_top", "vif", dif);
    run_test();
  end
endmodule
