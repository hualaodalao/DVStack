// DvStack UVM 骨架 filelist。路径相对本文件所在目录；dv build（S6）改写为绝对路径后使用。
// 需先于本文件编译 uvm_pkg（VCS 用 $UVM_HOME/dpi + uvm_pkg.sv；Verilator 用 verilator/uvm + +define+UVM_NO_DPI）。
+incdir+base
+incdir+agent
+incdir+scoreboard
+incdir+checker
+incdir+coverage
+incdir+vip
+incdir+ral
+incdir+c
clk_rst/dvstack_clk_rst_if.sv
dvstack_pkg.sv
