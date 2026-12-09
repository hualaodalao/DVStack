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
| subsystem | 一个功能块（DMA、加速器、LLC） | `tb/<dut>/`：UVM env + VIP + scoreboard | uvm_lib 骨架、协议 VIP、C golden、flow/regress |
| SoC | 多子系统 + CPU + 存储 | `tb/soc/`：被动 UVM monitor + 自检查 C 测试 | 被动 VIP、联合 scoreboard、C harness |

两级复用指 subsystem 与 SoC 之间：subsystem 的 agent 以 passive 模式进 SoC env，scoreboard 并入联合检查，C 测试在两级之间原样复用。

---

## 3. 分层混合方法

| 关注点 | 方法 | 工具 |
|---|---|---|
| 功能收敛 | UVM constrained-random + scoreboard + 功能覆盖率 | VCS（签核）；Verilator 仅冒烟 |
| 数值正确性 | C golden model 经 DPI-C 挂 scoreboard | 仿真器同上 |
| 软件/集成 | 自检查 C 测试（中断、DMA 描述符、启动） | 仿真器；同一份 C 可上 FPGA/硅后 |
| 控制逻辑 | formal：连接性、死锁、仲裁；"证小、仿真证大" | 当前 sby，商业 FPV 后续接入 |

原则：一个 testpoint 只选一种主方法，其他方法作为补充在 testplan 的 `method` 中列出。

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

## 6. 签核门禁（概览，S12 实现）

| 门禁 | 条件 | 数据来源 |
|---|---|---|
| 覆盖率 | 每个 P0/P1 testpoint 的 coverage 达阈值，或 waiver | 覆盖率报告 × testplan |
| 回归 | nightly 全过，失败已 triage | regress/results |
| formal | testplan 中 method 含 formal 的 testpoint 全部 proof 或 CEX 已处理 | formal 结果 |
| review | testplan/env/code review 完成，status=reviewed 以上 | testplan status |

waiver 必须可追溯（记录人、原因、到期），不允许覆盖率缺口被静默忽略。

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
dv coverage && dv gate              # 11. 收敛与门禁（S8/S12）
```

标注 story 的命令尚未实现；当前可用：`dv init`、`dv testplan check`、`dv testplan md`、`dv sync`、`dv lint`、`dv lint filelist`、`dv build`、`dv run`、`dv wave`、`dv regress`。
