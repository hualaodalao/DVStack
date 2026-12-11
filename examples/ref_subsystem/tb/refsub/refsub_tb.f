// refsub tb 文件清单。路径相对 tb/refsub/。
// dv build 合并顺序：uvm → uvm_lib → components → design（dv.toml [[design]] 的 <repo>.dv.f）→ 本文件 → tests。
+incdir+top
+incdir+env
top/refsub_apb_if.sv
top/refsub_axi_if.sv
wrappers/refsub_wrap.sv
env/refsub_pkg.sv
top/refsub_top.sv
top/refsub_sva_bind.sv
