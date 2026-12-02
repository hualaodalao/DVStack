# CONTEXT — DvStack（framework 公共仓库）

- 定位：验证流程框架，pip 包名 `dvstack`，CLI `dv`；不含任何 DUT/RTL。
- 两层模型：framework（本仓库）↔ user repo（`dv init` 生成，含 tb/tests/c_cases/testplan/testlist）。
- design 仓库契约：`filelists/<repo>.dv.f` + 可选 `deps.yaml`，`dv sync` 导入到 user repo `.dv/designs/`。
- 工具版本：`src/dvstack/toolchain.yaml`（仿真器/波形/Python/可选 formal），本机 bootstrap 用 Verilator 5.050 + surfer 0.7.0 + sby 0.71。
- 代码布局：所有随包内容在 `src/dvstack/`（`hdl/`、`templates/`、两个 yaml），根目录只放 docs/skills/tests/.agent。
- 规范：`docs/framework_spec.md`（已定义/已实现/已验证三档，每实现完一个 story 更新）；方法学 `docs/methodology.md`、case 规范 `docs/testcase_guide.md`、评审 `docs/review_checklist.md`。
- story 计划：`.agent/plan-<story>.md`；主计划 `plan-verification-framework.md`（仓库根）。已完成 S1、S2、S3；下一步 S4 / S6（S3b RAL 依赖 S6，S3c 协议 VIP 导入依赖 S6）。
- UVM 骨架（S3）：`src/dvstack/hdl/uvm_lib/`，hook 签名与禁止项见其 README；用户 tb 只实现 hook，流程由基类固化，结果行 `DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<PASS|FAIL>`；cfg/vif 显式句柄传递，config_db 只做 top→test 的 vif 分发。
- Verilator 冒烟路径：固定 `+define+UVM_NO_DPI`；verilator/uvm 源码拉到 `.tools/verilator-uvm/`（gitignore）；spike 结论见 `.agent/spike-verilator-uvm.md`。坑：`final` 不支持、covergroup 不采集、vif 不能与 null 比较、`-f` 相对路径按 cwd 解析、/tmp 下新二进制会卡 dyld（exit 137 无输出，须在项目 build/ 下运行）。
- 最小可运行示例：`examples/minimal/run_verilator.sh <test> <seed>`（S6 flow 的验证对象）。
- testplan：`testplan/<dut>_testplan.yaml` 为唯一真源，`dv testplan check` / `dv testplan md`（spec §12）；covergroup 命名 `cg_<dut>_tp<nn>_<mm>`。
- 用户规则：design 内部目录/lint/cdc 不规定；宏 define 允许在 design filelist；不设全局缓存。
