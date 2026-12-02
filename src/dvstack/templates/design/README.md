# design 仓库契约骨架

DvStack 只规定两件事（见 framework_spec.md §4.3）：

1. `filelists/<repo>.dv.f`：一个仓库一个 filelist，命名固定。路径相对仓库根、不引用其他仓库的 `-f`、不含 `-pvalue`/`-parameters`；`+define+`/`+incdir+` 允许。
2. 可选 `deps.yaml`：声明依赖的其他 design 仓库。

design 内部目录结构、lint、cdc 不在契约范围内。综合用什么文件集由 design 自己决定。

使用：把 `filelists/REPO.dv.f` 改名为 `filelists/<你的仓库名>.dv.f`，删除不需要的行。
