# S1 仓库骨架与规范 — 实施计划（已完成 2026-12-02）

> 状态：已完成 ｜ 日期：2026-12-02
> 规范文档：`docs/framework_spec.md`（本 story 落地后更新为 as-built）
> 依据：主计划 `plan-verification-framework.md` + 与用户对齐的 4 条修正

---

## 0. 相对主计划的修订

| 项 | 主计划 | 修订为 |
|---|---|---|
| D1 仓库位置 | 占位 `verif-framework/` | 当前目录 `DvStack/`，作为 framework 公共仓库 |
| 分发 | 未定义 | pip wheel（HDL 随包），用户 `dv init` 生成自己的仓库 |
| RTL | framework 内 `rtl_wrap/` 做 Chisel→SV 映射 | 不做 Chisel 对接；design 仓库按契约（spec §4.3）导入 `.dv/designs/`，`hdl/rtl_wrap/` 只放 wrapper jinja 模板（S4） |
| lib | "cell/rtl 以 submodule 纳入" | lib = 宏行为模型；`components.yaml` manifest 锁版本，`dv sync` 拉到用户仓库 `.dv/components/` |
| design 导入 | 未定义 | user repo 不含 RTL；`dv.toml [design]` 登记顶层仓库（name/url/ref），design 仓库只须提供 `filelists/<repo>.dv.f`（可含 define）+ 可选 `deps.yaml`，`dv sync` 递归导入并写 `dv.lock`；不规定 design 内部目录/lint/cdc |
| S1 产出 | 单仓库目录树 + 规范文档 | framework 骨架 + toolchain/components schema + user repo 脚手架模板 + spec |

---

## 1. 目标

建立 DvStack framework 骨架，使以下三件事可验证：
1. `pip install -e .` 成功，`dv --version` 输出版本，HDL/模板/YAML 随包安装。
2. `dv init <path>` 生成一个结构完整的 user repo 骨架（spec §3 目录 + dv.toml + Makefile + .gitignore，不含 RTL）。
3. `toolchain.yaml` / `components.yaml` / `dv.toml` / config yaml / `deps.yaml` 的 schema 在 spec 中钉死，后续 story 直接填内容。
4. design 团队可按 `templates/design/` 建立符合契约（spec §4.3）的设计仓库。

非目标：uvm_lib 内容（S3）、wrapper 模板内容（S4）、sync 克隆/校验与 build/run（S6）。

---

## 2. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | `git init` + 目录骨架 | `src/dvstack/`、`hdl/{uvm_lib,vip,rtl_wrap}/`、`templates/{project,design}/`、`docs/`、`skills/`、`tests/`、`.agent/` |
| ② | 打包与 CLI 占位 | `pyproject.toml`（name dvstack、script `dv=dvstack.cli:main`、package data 含 hdl/templates/*.yaml）；`cli.py` 仅 `--version` 与 `init` |
| ③ | 版本注册表 | `toolchain.yaml`（spec §4.1 格式；verilator/surfer/sby/python 填本机实测值，vcs/xrun/verdi/商业 FPV 填 TBD）、`components.yaml`（schema 见 spec §4.2；lib source 填 TBD） |
| ④ | user repo 脚手架 | `templates/project/`：`dv.toml.j2`（含 `[design]` 示例条目）、`Makefile`、`.gitignore`、`.agent/CONTEXT.md`、`tb/<dut>/{top,wrappers,configs,agents,env}/.keep`、`tests/<dut>/{directed,random,c,formal}/.keep`、`c_cases/<dut>/{common,golden,selftest}/.keep`、`regress/testlists/.keep`、`tb/<dut>/configs/cfg_example.yaml` 示例 |
| ⑤ | design 仓库契约骨架 | `templates/design/`：`filelists/<repo>.dv.f` 示例（相对路径 + `+incdir+` + `+define+`）、`deps.yaml` 示例、`README.md` 写明固定命名与三条 filelist 规则；不含目录/lint 规定 |
| ⑥ | `dv init` | 拷贝模板并渲染 `<dut>` 名与 project 名；已有目录不覆盖 |
| ⑦ | 文档 | `.agent/CONTEXT.md`（仿真器=VCS、语言=UVM+C+Python、两层模型 + design 契约）；主计划 S1/S4 条目按 §0 修订 |

---

## 3. 验收（全部通过 2026-12-02）

- [x] `.venv` 中 `pip install -e .` 成功；`dv --version` 输出 `dvstack 0.1.0`
- [x] wheel 含 `hdl/`、`templates/`、`toolchain.yaml`、`components.yaml`（14 个数据文件）
- [x] 干净 venv 装 wheel 后 `dv init /tmp/demo_dv --dut workerbee` 生成 spec §3 全部目录（不含 `rtl/`），`dv.toml`/Makefile 已渲染
- [x] `git status` 无产物泄露（.gitignore 覆盖 build/ .dv/ results/ coverage/）
- [x] `templates/design/filelists/REPO.dv.f` 示例只含相对路径、无外部 `-f`、无 `-pvalue`，define 允许
- [x] `tests/test_init.py` 4/4 通过
- [x] `docs/framework_spec.md` 升为 as-built；主计划 §0/§3/S1/S4/JSON 已修订

实现偏差：为让 package data 随 wheel 分发，`hdl/`、`templates/`、两个 yaml 从仓库根移入 `src/dvstack/`；空目录用 `layout.yaml` 声明而不是 `.keep`；渲染用 `string.Template`（无 jinja 依赖，Makefile 中 `$$` 转义）；`skills/` 暂未创建（空目录不进 git，待 story 认领）。

---

## 4. 已定事项

- 包名 `dvstack`、CLI `dv`（不再待确认）
- toolchain.yaml 版本值由后续开发者填写，范围：仿真器/波形/Python + 可选 formal 组；本机 bootstrap 用已安装的 Verilator 5.050、surfer 0.7.0、sby 0.71、Python 3.15.2，VCS/xrun/Verdi/商业 FPV 填 TBD；不含综合工具
- components.yaml 的 lib `source` 由开发者指定服务器地址，当前填 TBD

---

## 5. 依赖

无。后续 S3/S4/S6 均在本骨架上填内容。
