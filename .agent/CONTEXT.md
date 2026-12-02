# CONTEXT — DvStack（framework 公共仓库）

- 定位：验证流程框架，pip 包名 `dvstack`，CLI `dv`；不含任何 DUT/RTL。
- 两层模型：framework（本仓库）↔ user repo（`dv init` 生成，含 tb/tests/c_cases/testplan/testlist）。
- design 仓库契约：`filelists/<repo>.dv.f` + 可选 `deps.yaml`，`dv sync` 导入到 user repo `.dv/designs/`。
- 工具版本：`src/dvstack/toolchain.yaml`（仿真器/波形/Python/可选 formal），本机 bootstrap 用 Verilator 5.050 + surfer 0.7.0 + sby 0.71。
- 代码布局：所有随包内容在 `src/dvstack/`（`hdl/`、`templates/`、两个 yaml），根目录只放 docs/skills/tests/.agent。
- 规范：`docs/framework_spec.md`（已定义/已实现/已验证三档，每实现完一个 story 更新）；方法学 `docs/methodology.md`、case 规范 `docs/testcase_guide.md`、评审 `docs/review_checklist.md`。
- story 计划：`.agent/plan-<story>.md`；主计划 `plan-verification-framework.md`。已完成 S1、S2。
- testplan：`testplan/<dut>_testplan.yaml` 为唯一真源，`dv testplan check` / `dv testplan md`（spec §12）；covergroup 命名 `cg_<dut>_tp<nn>_<mm>`。
- 用户规则：design 内部目录/lint/cdc 不规定；宏 define 允许在 design filelist；不设全局缓存。
