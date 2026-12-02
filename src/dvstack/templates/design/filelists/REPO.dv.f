# 示例：filelists/<repo>.dv.f。把 REPO 换成仓库自己的名字。
# 规则（dv lint filelist 检查）：
#   1. 文件路径相对仓库根，不含绝对路径、不含 ..
#   2. 不出现指向其他仓库的 -f，不出现 -pvalue / -parameters
#   3. +define+ / -define / +incdir+ / -v / -y 允许；与 dv config 的 define 同名不同值时 dv build 报错
+incdir+rtl/include
+define+SIM=1
rtl/top.sv
rtl/submodule/*.sv
