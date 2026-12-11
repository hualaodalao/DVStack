// vipdemo tb 文件清单。路径相对 tb/vipdemo/。
// dv build 合并顺序：uvm → uvm_lib → components（vip.apb / vip.axi）→ design → 本文件 → tests。
// VIP 的 interface 与 package 来自 component 段，这里只列本仓库自己的文件。
+incdir+top
+incdir+env
wrappers/vipdemo_wrap.sv
env/vipdemo_pkg.sv
top/vipdemo_top.sv
