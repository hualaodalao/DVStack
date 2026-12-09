# CONTEXT — DvStack（framework 公共仓库）

- 定位：验证流程框架，pip 包名 `dvstack`，CLI `dv`；不含任何 DUT/RTL。
- 两层模型：framework（本仓库）↔ user repo（`dv init` 生成，含 tb/tests/c_cases/testplan/testlist）。
- design 仓库契约：`filelists/<repo>.dv.f` + 可选 `deps.yaml`，`dv sync` 导入到 user repo `.dv/designs/`。
- 工具版本：`src/dvstack/toolchain.yaml`（仿真器/波形/Python/可选 formal），本机 bootstrap 用 Verilator 5.050 + surfer 0.7.0 + sby 0.71。
- 代码布局：所有随包内容在 `src/dvstack/`（`hdl/`、`templates/`、两个 yaml），根目录只放 docs/skills/tests/.agent。
- 规范：`docs/framework_spec.md`（已定义/已实现/已验证三档，每实现完一个 story 更新）；方法学 `docs/methodology.md`、case 规范 `docs/testcase_guide.md`、评审 `docs/review_checklist.md`。
- story 计划：`.agent/plan-<story>.md`；主计划 `plan-verification-framework.md`（仓库根）。已完成 S1、S2、S3、S4、S6、S7；下一步 S8（S8 覆盖率依赖 S7 产物，已解锁）/ S3b / S3c。
- UVM 骨架（S3）：`src/dvstack/hdl/uvm_lib/`，hook 签名与禁止项见其 README；用户 tb 只实现 hook，流程由基类固化，结果行 `DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<PASS|FAIL>`；cfg/vif 显式句柄传递，config_db 只做 top→test 的 vif 分发。
- flow（S6）：`src/dvstack/flow/`（config / toolchain / sync / lint / filelist / build / run + backends/{verilator,vcs}）；命令 `dv sync | lint | lint filelist | build | run | wave`。合并 filelist `build/<dut>/<cfg>/files.f`（绝对路径，顺序 uvm → uvm_lib → components → design → tb → tests → wave bind → exit bind）；运行产物 `regress/results/runs/<dut>/<cfg>/<test>_s<seed>/`。增量 stamp 覆盖 filelist 文件与 `+incdir+`/`-y` 目录下的 HDL 文件。Verilator backend 已本机验证，**VCS backend 只写未验证**。
- Verilator 冒烟路径：固定 `+define+UVM_NO_DPI`；verilator/uvm 源码由 `dv sync` 拉到 user repo `.tools/verilator-uvm/`（gitignore）；spike 结论见 `.agent/spike-verilator-uvm.md`。坑：covergroup 不采集、vif 不能与 null 比较、`-f` 相对路径按 cwd 解析、/tmp 下新二进制会卡 dyld（exit 137 无输出，须在项目 build/ 下运行）、本机缺 lz4 头故 `--trace-fst` 不可用（波形落 VCD）。上游 5.050 bug：`VlProcess::t_currentp` 悬垂导致 heap 破坏、退出阶段偶发 SIGABRT（rc=-6，与波形无关），故 `dv build` 生成 `dvstack_exit.sv`（`final` 块按 `dvstack_metrics::exit_status` flush 后 DPI `_exit`，模块级 `final` 可用）。
- 最小可运行示例：`examples/minimal/`，用 `dv sync → dv lint → dv build → dv run -t <test>` 跑（见其 README）；`tb/demo/configs/` 有 cfg_example / cfg_narrow 两个 yaml，`dv build`/`dv run` 必须显式给 `--config`。
- rtl_wrap（S4）：`src/dvstack/hdl/rtl_wrap/{wrap.sv.tmpl,bind.sv.tmpl}` 参考模板（`dv init` 不渲染 .sv，只渲染 `tb/<dut>/wrappers/README.md`）；if 模板唯一真源是 `templates/tb/if.sv.tmpl`；参数链 `<dut>_top` parameter（tb config `params:` 的 `-G`）→ wrapper → DUT，wrapper 内不写死 DUT 参数；Verilator 编译固定加 `--assert`，bind 断言失败即终止仿真（无 `DV_RESULT` 行 → `dv run` 判 FAIL、回归 kind=crash）；接入指南 `docs/design_onboarding.md`。
- testplan：`testplan/<dut>_testplan.yaml` 为唯一真源，`dv testplan check` / `dv testplan md`（spec §12）；covergroup 命名 `cg_<dut>_tp<nn>_<mm>`。
- regress（S7）：`src/dvstack/regress/`（testlist / runner / result / triage / report）；`dv regress [-l <testlist>]` 展开 test × config × seed × iteration，串行预 build 后线程池并行（`--jobs`，默认 `min(8, cpu)`）；kind ∈ pass/fail/crash/timeout，`verdict = (kind == expect)`，`expect: fail` 让负向 case 进回归；重试只针对 crash/timeout；聚类签名 `kind|错误 id|归一化消息`；产物 `regress/results/<dut>_<tier>_<date>_<hash>[_rN]/{summary.json,report.md,runs/…}` + `history.jsonl`；`--only-failed <run_id>` 复跑、`--wave-on-fail` 落波形并标 `nondeterministic`、`--junit` 出 XML。`flow/run.py` 已拆出 `simulate()`（`dv run` 行为不变），`dv wave --run-dir <dir>` 打开回归产物里的波形。
- 用户规则：design 内部目录/lint/cdc 不规定；宏 define 允许在 design filelist；不设全局缓存。
