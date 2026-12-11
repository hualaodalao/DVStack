// socdemo tb 文件清单。路径相对 tb/socdemo/。
// dv build 合并顺序：uvm → uvm_lib → components（vip.apb）→ design → 本文件 → tests。
+incdir+top
+incdir+env
top/socdemo_if.sv
wrappers/socdemo_wrap.sv
env/socdemo_pkg.sv
top/socdemo_top.sv
