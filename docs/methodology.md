# DvStack 验证方法学总纲

> 适用范围：使用 DvStack 的所有项目。规范细节（目录、schema、ID）见 `docs/framework_spec.md`；本文只讲方法与流程。

---

## 1. 定位

DvStack 是**流程与约束**，不是某个 DUT 的 testbench。它规定验证工作从 testplan 到 signoff 的链路怎么走、每步的产物长什么样、谁检查；DUT 相关的一切（RTL、tb、case、testplan 内容）都在用户仓库和设计仓库中。

---

## 2. 验证层级与两级复用

| 层级 | 对象 | 环境 | 复用点 |
|---|---|---|---|
| unit | 单个模块/PE | 用户自建，可用 UVM 或 Verilator 直测 | wrapper 模板、C golden |
| subsystem | 一个功能块（DMA、加速器、LLC） | `tb/<dut>/`：UVM env + VIP + scoreboard | uvm_lib 骨架、协议 VIP（`vip.apb` / `vip.axi`，按需加载）、C golden、flow/regress |
| SoC | 多子系统 + 存储 + 中断 | `tb/<dut>/`：被动 UVM monitor + 自检查 C 测试 | 被动 VIP（`vip.apb` passive；AXI4 VIP 无 passive monitor，在 tb 侧自写）、`dvstack_checker_base` 联合检查、`c_cases/_shared/` C harness |

两级复用指 subsystem 与 SoC 之间：subsystem 的 agent 以 passive 模式进 SoC env，scoreboard 并入联合检查，C 测试在两级之间原样复用。
SoC 层的形态、描述符链与多主一致性怎么判见 `docs/soc_guide.md`（示例 `examples/soc_minimal`）。

---

## 3. 分层混合方法

| 关注点 | 方法 | 工具 |
|---|---|---|
| 功能收敛 | UVM constrained-random + scoreboard + 功能覆盖率 | VCS（签核）；Verilator 仅冒烟 |
| 数值正确性 | C golden model 经 DPI-C 挂 scoreboard | 仿真器同上 |
| 软件/集成 | 自检查 C 测试（中断、DMA 描述符、启动） | 仿真器；同一份 C 可上 FPGA/硅后 |
| 控制逻辑 | formal：连接性、死锁、仲裁；"证小、仿真证大" | 当前 sby，商业 FPV 后续接入 |

原则：一个 testpoint 只选一种主方法，其他方法作为补充在 testplan 的 `method` 中列出。

C 辅助 case 口径（S5 已实现）：C 源码只依赖 `dvstack_c_plat.h`，不含仿真器头，换平台层实现即可上 FPGA/硅后。
golden 是普通 C 函数，签名由 DUT 语义决定，由 `tb/<dut>/` 里 `import "DPI-C"` 调用（framework 不规定签名）；
自检查 C 测试的结论只认 `dv_status(DV_STATUS_PASS|FAIL)`——没回报 PASS 一律判 FAIL，入口返回值只进日志。
`c` case 用"被动 agent + SV 桥驱动"双轨：激励与自检在 C 侧，monitor 照常观测，期望事务由桥写进 `sb.exp_imp`，scoreboard 仍按 exp/act 语义比对。
跑法、桥 hook 与排错见 `docs/c_case_guide.md`。

---

## 4. 追溯链

```
feature ──► testpoint (TP-<dut>-<nn>.<mm>) ──► case (<dut>_tp<nn>_<mm>_<kind>_<idx>)
                      │                                │
                      ▼                                ▼
                coverage (cg_<dut>_tp<nn>_<mm>)   testlist (tier/configs/seeds)
                      │                                │
                      └──────────► signoff ◄──────────┘
                                （覆盖率 + 回归 + formal + review）
```

- `testplan/<dut>_testplan.yaml` 是唯一真源；`dv testplan md` 渲染的表只给人看。
- `dv testplan check` 保证：ID 唯一、case 文件存在且 kind 匹配、无孤儿 case、coverage 名对应 testpoint、config 存在。
- S8 用 covergroup 名把覆盖率数据库对回 testpoint；S12 用 status 做门禁。

---

## 5. 回归 tier

| tier | 内容 | 运行时机 | 时长目标 |
|---|---|---|---|
| smoke | 每个 testpoint 至少 1 个 case，seed 1 | 每次提交 | 分钟级 |
| nightly | 全部 case，每 case 多 seed | 每晚 | 小时级 |
| weekend | nightly + 长时随机 + formal | 每周 | 夜级 |

testlist 在 `regress/testlists/<dut>_<tier>.yaml`，case 通过 `tp` 字段回指 testpoint。

`dv regress` 跑法与 triage 循环（S7 已实现）：

```bash
dv regress -l regress/testlists/<dut>_smoke.yaml          # 展开 test × config × seed × iteration，并行跑
dv regress -l … --list                                     # 只看展开结果，不编译不跑
dv regress --only-failed <run_id>                          # 只复跑上次不符合期望的 job
dv regress -l … --wave-on-fail                             # 失败 job 同 seed 复跑一次并落波形
```

- 产物：`regress/results/<run_id>/{summary.json,report.md}` + 每次 job 的 `runs/<dut>/<cfg>/<test>_s<seed>/`；`regress/results/history.jsonl` 每次回归追加一行，用于看某个 case 是否长期挂。
- 报告先按失败签名聚类（`kind|错误 id|归一化消息`），再给失败明细与按 tp / config 的汇总；每条失败附 `dv run` 复现命令与 `dv wave --run-dir` 看波形命令。
- 负向 case 用 `expect: fail` 登记，判定按期望，不影响退出码。
- kind 为 `crash` / `timeout` 才会重试（`--retries`），真实 `fail` 不重试；`--wave-on-fail` 或 `iterations > 1` 出现结果不一致时标 `nondeterministic`，优先按环境问题处理。

---

## 6. 签核门禁（已实现：S12）

| 门禁 | 条件 | 数据来源 |
|---|---|---|
| 覆盖率 | 每个 P0/P1 testpoint 的 coverage 达阈值，或 waiver | `dv coverage` 的 `summary.json` / `report.md` × testplan |
| 回归 | nightly 全过，失败已 triage | regress/results |
| formal | method 含 formal 的 testpoint 全部 `proved`，或 `bounded_pass` 已注明 depth、或 `cex` 已处理 | `dv formal` 的 summary/report |
| review | testplan/env/code review 完成，status=reviewed 以上 | testplan status |

waiver 必须可追溯（记录人、原因、到期），不允许覆盖率缺口被静默忽略。

覆盖率判定口径（S8 已实现）：`dv regress --cov` 采集，`dv coverage` 合并最近一次带 coverage 的 run 并出报告。
code 覆盖率只统计 `coverage/<dut>.yaml` 的 `scope`（默认只 design；UVM 源永远排除），阈值按 line / toggle / branch / expr 逐项判定；
functional 与 testplan 的 `coverage:` 条目双向对账——登记了但 dat 里没有对应点是**缺口**，无条件阻断，有数据但没登记只 warn；
结论 = code 阈值全达标 且 functional 达标 且 无缺口，退出码 0 / 1。跨 config 合并必须显式 `--all-configs`（不同 `params` 的点集不同，分母不可比）。
coverpoint 引用外层 class 成员会让 Verilator 整组忽略该 covergroup（`%Warning-COVERIGN`），`dv build --cov` 会告警、报告里列进缺口与 COVERIGN 两节——这是 functional coverage 静默失效最常见的来源。
跑法、设置文件与报告判读见 `docs/coverage_guide.md`。

formal 判定口径（S9 已实现）：`proved` 才是无界证明；`bounded_pass` 只是 depth 内无反例，**不等于证明**；
`cex` 是找到反例（负向用例用 `expect: cex` 登记）；`unknown` 是归纳未闭合，需要补不变量或降级为有界结论。
每个 case 的 assume 都要人工确认没有过约束，`cover` 用来确认断言前提可达。跑法与报告判读见 `docs/formal_guide.md`。

门禁落地口径（S12 已实现）：`dv gate` 只读 regress / coverage / formal 的已有 `summary.json` + testplan + `signoff/<dut>.yaml`，不重跑任何工具；
四项门禁逐项出 `pass` / `waived` / `fail` / `na`，全部不在 `fail` 才算签核通过（退出码 0）。
判定比三个 run 的顶层 verdict 更严：回归要求每个含 `dir`/`rand`/`c` 的 P0/P1 testpoint 至少一个 `verdict=ok` 的 job，覆盖率要求 P0/P1 登记的条目全命中，
formal 要求 testplan 里的 formal case 都在这次 run 里且 `verdict=ok`，`bounded_pass` / `unknown` 必须在 `formal/<dut>.yaml` 显式声明 `expect` 或挂 waiver。
数据源缺失与 testlist 陈旧（`testlist.sha256` 与当前文件不符）直接 FAIL 且不可 waiver；waiver 必填记录人、批准人、原因与到期日，过期即重新阻断，未被引用的 waiver 报 warn。
跑法、waiver 写法与报告判读见 `docs/gate_guide.md`。

---

## 7. 角色与评审入口

| 角色 | 负责 | 产物 |
|---|---|---|
| design | RTL、`filelists/<repo>.dv.f`、`deps.yaml` | design 仓库 |
| dv | testplan、tb、case、testlist、triage | user repo |
| 复用维护 | uvm_lib、VIP、flow | framework |

三类评审，checklist 见 `docs/review_checklist.md`：
1. **testplan review**：RTL freeze 前完成，逐 feature 核对 testpoint 完整性。
2. **env review**：env 首版跑通后，核对 hook-only、passive 模式、scoreboard 检查项。
3. **code review**：每个 case 合入前。

---

## 8. 一次完整的验证流程（命令面）

```
dv init proj && cd proj            # 1. 建仓库
dv sync                            # 2. 导入 design 仓库与组件（S6）
dv lint filelist                   # 3. 核对 design filelist 契约（S6）
# 4. 写 tb/<dut>/：config、wrapper、env（见 testcase_guide）
# 5. 写 testplan/<dut>_testplan.yaml
dv testplan check && dv testplan md   # 6. 自检 + 渲染送 review
# 7. 写 case，登记到 testplan，写 regress/testlists/<dut>_smoke.yaml
dv lint && dv build --dut <dut>     # 8. 结构检查 + 编译（S6）
dv run -t <case>                   # 9. 单跑，看 DV_RESULT 行
dv regress -l regress/testlists/<dut>_smoke.yaml   # 10. 回归 + triage（S7）
dv regress --cov -l regress/testlists/<dut>_smoke.yaml   # 11. 带覆盖率采集的回归（S8）
dv formal                          # 12. formal case（sby），报告在 formal/results/<run_id>/（S9）
dv coverage                        # 13. 合并 + scope + testplan 对账 + 阈值，报告在 coverage/results/<run_id>/（S8）
dv gate                            # 14. 门禁汇总（S12）
```

标注 story 的命令尚未实现；当前可用：`dv init`、`dv testplan check`、`dv testplan md`、`dv sync`、`dv lint`、`dv lint filelist`、`dv build`、`dv run`、`dv wave`、`dv regress`、`dv formal`、`dv coverage`、`dv gate`。
