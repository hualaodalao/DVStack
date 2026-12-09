# S7 Python 回归引擎（testlist + 并行调度 + triage）— 实施计划（as-built）

> 状态：已完成（as-built）｜ 计划：2026-12-09 ｜ 实施：2026-12-09
> 规范：`docs/framework_spec.md` §7（testlist `configs:` 过滤）、§8（`regress/results/<dut>_<tier>_<YYYYMMDD>_<hash>/`）、§9（`dv regress -l <testlist>`）、§12.3 规则 7、§12.4 testlist schema；`docs/methodology.md` §5 回归 tier、§6 门禁
> 依赖：S6（`flow/run.py` 的 `run()` / `run_dir()` / `DV_RESULT_RE`、`flow/build.py` 增量编译、`flow/config.py` 的 config 缺省规则）
> 后续：S8（覆盖率合并，读回归产物）、S12（门禁读 `summary.json`）

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | 运行产物落点 | 回归**自包含**：`regress/results/<run_id>/runs/<dut>/<cfg>/<test>_s<seed>[_i<k>]/`；`dv wave` 新增 `--run-dir <dir>`（缺省仍按 S6 的 `regress/results/runs/...`） | 沿用 S6 共享 `runs/` 树，回归目录只放汇总 | 共享树会让两次回归互相覆盖、丢历史；自包含后 triage 报告里的路径永久有效，`dv run` 行为不变 |
| T2 | testlist schema | 保持 §12.4 字段不变，新增**可选** `iterations` / `tags` / `timeout` / `retries` / `expect` / `defaults.seed_base`；出现未知字段直接报错 | 自由字段、忽略未知键 | 拼错 `confgs` 静默失效是最容易踩的坑，宁可报错 |
| T3 | seed 展开 | `seeds: N`（int）→ `seed_base … seed_base+N-1`（`seed_base` 默认 1，`--seed-base` 可覆盖，CI 可传日期/时间戳）；`seeds: [..]`（list）→ 显式 | 固定 1..N | nightly 每天换 seed 才有意义；显式 list 保留可复现性 |
| T4 | 并行调度 | `ThreadPoolExecutor` + `--jobs`（默认 `min(8, cpu_count)`）；**先串行预 build 每个 (dut, config) 一次**，再并行跑 | 多进程池；边跑边按需 build | 仿真本身已是子进程，线程池足够；并发 build 同一 build 目录会踩 stamp/obj_dir 竞态；Verilator 编译自身已 `-j` |
| T5 | 重试 | 默认 `--retries 0`；**只重试 `crash` / `timeout`**（无 `DV_RESULT` 行或超时），有 `DV_RESULT STATUS=FAIL` 的真实失败不重试；`--retry-all` 放开；每次尝试都记录 | 失败一律重试 | 真实 mismatch 重跑只是浪费时间；崩溃/挂死才可能是环境抖动 |
| T6 | 失败分类与聚类 | kind ∈ `pass` / `fail`（有 DV_RESULT）/ `crash`（无 DV_RESULT，rc≠0）/ `timeout`；聚类签名 = (kind, 首个 `UVM_ERROR`/`UVM_FATAL` 的 id + 归一化消息)，归一化把数字/十六进制/路径换成占位符；报告另给按 tp / config / test 的汇总 | 只按 test 聚合 | 按签名聚合才能看出"12 个 case 挂在同一个 scoreboard 报错"；按 tp/config 是给人排优先级的 |
| T7 | 结果库 | JSON：`summary.json`（一次回归一个文件，含全部 job 记录）+ `regress/results/history.jsonl`（每次回归追加一行，便于看某个 case 是否长期挂）；JUnit XML 由 `--junit <file>` 按需产出 | SQLite | 没有跨库查询需求；JSON 可 diff、可归档、CI 友好；S12 门禁直接读 `summary.json` |
| T8 | triage 闭环 | `--only-failed <run_id>` 只重跑上次失败的 job（从该 run 的 `summary.json` 重建）；`--wave-on-fail` 对失败 job 用同 seed 重跑一次带波形，两次结果不一致标 `nondeterministic` | 失败后人工 `dv run --wave` | 报告里直接给出 `dv wave --run-dir …` 命令；nondeterministic 标记是 triage 第一手线索 |
| T9 | `expect: fail` | 允许负向 case 进回归（`expect: fail`），判定按期望，不影响退出码 | 负向 case 永远排除在 testlist 外 | 否则负向 case 只能靠人记着单跑；`examples/minimal` 已有这种 case |
| T10 | CI 入口 | 退出码：全部 job 符合期望 = 0，否则 1（build 失败、testlist 非法也 = 1）；产物 `summary.json` + `report.md`；`--list` 只打印展开后的 job 列表不执行 | 只靠日志 | CI 需要机器可读结果 + 可直接展示的报告 |
| T11 | 与 `dv run` 的关系 | `flow/run.py` 拆出 `simulate()`（不 build、run_dir 可指定、返回结构化结果），`run()` = `find_test` + `build` + `simulate`，**签名与行为不变**（现有单测继续绿）；回归只调 `simulate()` | 回归自己再写一份运行逻辑 | 两份逻辑必然漂移（plusargs 拼装、超时、DV_RESULT 解析只有一份） |
| T12 | 回归前置检查 | 默认只做 `dv lint`（ERROR 阻断）+ testlist 自校验（字段合法、test 文件存在、config 存在、dut 在 `dv.toml`）；**不**默认跑 `dv testplan check` | 回归里强制 testplan check | testplan 还没写完时不该挡住回归；CI 里单独一步跑 `dv testplan check` |

---

## 1. 目标

1. 一条命令跑完一个回归集：`dv regress -l regress/testlists/demo_smoke.yaml`，输出每个 job 的 PASS/FAIL、汇总、`report.md` + `summary.json`，退出码与结果一致。
2. testlist 展开（test × config × seed × iteration）、并行调度、重试、seed sweep 全部由 dv 完成，用户只写 yaml。
3. 失败可 triage：按错误签名聚类，报告直接给出代表日志、首个错误行、复现命令（`dv run` / `dv wave --run-dir`）。
4. 不改动 `dv run` / `dv build` / `dv lint` 的现有行为；现有单测保持全绿。

---

## 2. 设计

### 2.1 命令面

```
dv regress [-l <testlist>] [--dut <name>]
           [--tag a,b] [--exclude-tag x,y]
           [--jobs N] [--retries N] [--retry-all]
           [--seed-base N] [--timeout S]
           [--wave | --wave-on-fail]
           [--only-failed <run_id>] [--list]
           [--junit <file>] [--strict]
```

| 参数 | 行为 |
|---|---|
| `-l/--testlist` | testlist yaml；缺省 = `regress/testlists/<dut>_smoke.yaml`（`--dut` 按 `resolve_dut` 规则） |
| `--tag` / `--exclude-tag` | 条目 `tags` 过滤（OR / 排除），用于"只跑某类" |
| `--jobs` | 并行度，默认 `min(8, os.cpu_count())` |
| `--retries` / `--retry-all` | 见 T5；条目 `retries` 可覆盖 |
| `--seed-base` | 覆盖 `defaults.seed_base`（默认 1） |
| `--timeout` | 单 job 超时，默认 600s；条目 `timeout` 可覆盖 |
| `--wave` / `--wave-on-fail` | 全量落波形 / 仅失败 job 复跑落波形 |
| `--only-failed <run_id>` | 只重跑该次回归中不符合期望的 job |
| `--list` | 只打印展开后的 job 列表（不 build 不跑），CI dry check 用 |
| `--junit <file>` | 额外产出 JUnit XML |
| `--strict` | 沿用 S6：toolchain 版本不符算错误 |

`dut` 由 testlist 的 `dut` 字段决定（必须在 `dv.toml project.duts` 中），回归不需要 `--dut`；`-l` 省略时才用 `--dut` 推缺省路径。

### 2.2 testlist schema（S7 落地，§12.4 兼容）

```yaml
dut: demo
tier: smoke                    # smoke | nightly | weekend
defaults:
  configs: all                 # all 或 [cfg_a, cfg_b]
  seeds: 1                     # int N（seed_base..seed_base+N-1）或显式 list
  seed_base: 1                 # 可选
  iterations: 1                # 可选：同一 (test, config, seed) 重复次数，查非确定性
  retries: 0                   # 可选
  timeout: 600                 # 可选
tests:
  - test: demo_tp01_01_rand_01
    tp: TP-demo-01.01          # 可选；缺省由 case 名解析 <dut>_tp<nn>_<mm>
    configs: [cfg_example]     # 可选，覆盖 defaults
    seeds: 3
    tags: [axi, write]         # 可选
    iterations: 2              # 可选
    retries: 1                 # 可选
    timeout: 120               # 可选
    expect: fail               # 可选：pass（默认）| fail
```

校验（ERROR 阻断，退出码 1）：`dut`/`tier` 合法；`tier ∈ smoke|nightly|weekend`；`tests` 非空；每条 `test` 在 `tests/<dut>/{directed,random,c}/` 存在；`configs` 展开结果都存在于 `tb/<dut>/configs/`（`all` → `list_configs()`，无 config 目录 → `["default"]`，与 S6 `resolve_config` 缺省规则一致）；`seeds` 为正 int 或非空 int list；未知字段报错；`tp` 给了就必须符合 `TP-<dut>-<nn>.<mm>`。重复 (test, config, seed, iteration) 去重并 WARN。

### 2.3 展开规则

job = `(test, tp, config, seed, iteration)`，展开顺序固定为 testlist 条目序 → config 字典序 → seed 升序 → iteration 升序，保证 `--list` 与报告稳定可 diff。

run 目录：`regress/results/<run_id>/runs/<dut>/<cfg>/<test>_s<seed>[_i<k>]/`（`iterations == 1` 时不加 `_i` 后缀），内含 `sim.log` / `result.yaml` / 波形文件（沿用 backend 的 `wave_file()`）。

`run_id = <dut>_<tier>_<YYYYMMDD>_<hash6>`，`hash6 = sha256(testlist 文本 + 展开后 job 列表 + dvstack 版本)[:6]`；目录已存在时追加 `_r2`、`_r3`…（`summary.json` 里记最终 `run_id`）。

### 2.4 调度

1. 解析 testlist → 展开 jobs → 前置检查（`dv lint` + testlist 自校验）。
2. 收集去重后的 `(dut, config)` 集合，**串行** `build()`（增量，第二次起基本零成本）；任一 build 失败 → 立即中止，退出码 1，不产出半份结果。
3. `ThreadPoolExecutor(max_workers=jobs)` 提交全部 job；每个 job 调 `flow.run.simulate()`（不 build），失败按 T5 重试；`--wave-on-fail` 时对失败 job 追加一次带波形的同 seed 复跑。
4. 进度行在锁内打印：`[3/12] demo_tp01_01_rand_01 cfg=cfg_example seed=2 PASS 1.4s`；全部结束后写结果库与报告，打印汇总。

### 2.5 结果记录

每个 job 一条记录（`summary.json` 的 `results` 数组）：

```json
{
  "test": "demo_tp01_01_rand_01", "tp": "TP-demo-01.01", "dut": "demo",
  "config": "cfg_example", "seed": 2, "iteration": 1,
  "expect": "pass", "kind": "fail", "verdict": "bad",
  "rc": 1, "timed_out": false, "reason": "",
  "attempts": [{"rc": 1, "kind": "fail", "seconds": 1.4}],
  "seconds": 1.4, "nondeterministic": false,
  "run_dir": "regress/results/demo_smoke_20261209_ab12cd/runs/demo/cfg_example/demo_tp01_01_rand_01_s2",
  "log": "…/sim.log", "wave": null,
  "error_id": "SCB_MISMATCH", "error_msg": "…", "cluster": "fail|SCB_MISMATCH|…"
}
```

`verdict`：`ok`（实际符合 `expect`）/ `bad`（不符合）。`summary.json` 顶层另含 `run_id`、`dvstack_version`、`started_at`/`finished_at`/`duration_s`、`testlist`（path + sha256 + dut + tier）、`toolchain`（sim + 实际版本）、`counts`（jobs / ok / bad / 按 kind）、`clusters`。`history.jsonl` 每次回归追加一行：`{run_id, started_at, testlist, tier, jobs, ok, bad, bad_tests:[…]}`。

### 2.6 失败分类与聚类

- `pass`：`DV_RESULT STATUS=PASS` 且 rc=0 且未超时。
- `fail`：日志有 `DV_RESULT` 行且 `STATUS=FAIL`（或 PASS 但 rc≠0）。
- `crash`：无 `DV_RESULT` 行且未超时。
- `timeout`：`subprocess` 超时。

首个错误提取：扫 `sim.log` 取第一条 `UVM_ERROR` / `UVM_FATAL` 行（`UVM_ERROR <file>(<line>) @ <time>: <id> [<comp>] <msg>`），取 `id` 与消息前 120 字符；`crash` 时退而取第一条 `%Error` / `Fatal` / `Segmentation fault` / `Aborted` 行；都没有则用 `reason`。归一化：数字 → `N`、十六进制 → `0xX`、路径 → `PATH`，去掉时间戳。

签名 = `kind|error_id|归一化消息`。聚类按签名分组，报告给出每簇：次数、涉及的 test / config / seed、去重后的 tp、代表 job 的日志路径与首个错误行。

### 2.7 报告与 CI

`report.md`（人看）：

1. 概览：run_id、testlist、tier、起止时间、仿真器与版本、jobs/ok/bad、按 kind 计数。
2. 失败聚类表：`签名 | 次数 | tests | configs | seeds | 代表日志`。
3. 失败明细表：`test | tp | config | seed | iter | kind | 首个错误 | 日志 | 复现命令`（复现命令给 `dv run -t … --config … --seed …` 与 `dv wave --run-dir …`）。
4. 按 tp / config 的 bad 计数汇总（定位"某个 testpoint 或某个 config 整体挂"）。
5. expected-fail 且符合期望的 job 单列（避免被当成漏跑）。
6. `--all` 时附全部 job 表（默认只列 bad + expected-fail）。

JUnit XML：`--junit <file>`，每个 job 一个 `<testcase name="<test>@<config>#s<seed>[_i<k>]" time="…">`，`bad` → `<failure message="<error_id>: <error_msg>">`，`expect: fail` 且符合期望 → 通过并带 `<system-out>` 标注。

退出码：全部 job `verdict == ok` → 0；否则 1（含 build 失败、testlist 非法、lint ERROR）。

### 2.8 模块布局与 `run.py` 拆分

```
src/dvstack/regress/
├── __init__.py
├── testlist.py     # schema 解析/校验/展开成 jobs（纯函数，可单测）
├── runner.py       # 前置检查、串行预 build、线程池调度、重试、wave-on-fail
├── result.py       # job 记录、summary.json / history.jsonl / junit
├── triage.py       # 日志首个错误提取、归一化、签名与聚类
└── report.py       # report.md 渲染
src/dvstack/flow/run.py   # 拆出 simulate()；run() 行为不变
src/dvstack/cli.py        # 挂 dv regress
tests/test_regress_*.py   # 纯 Python 单测（FakeBackend / 假 sim 脚本），不依赖仿真器
```

`flow/run.py` 拆分（保持 `dv run` 与现有单测不变）：

```python
def simulate(root, project, dut, config, test, seed, binary, backend,
             rd: Path, wave: bool = False, timeout: int = 600) -> dict:
    """跑一次已编译的仿真：拼 plusargs、写 sim.log、解析 DV_RESULT。"""

def run(root, project, dut, config, test, seed, wave=False, timeout=600, strict=False) -> dict:
    find_test(root, dut, test)
    backend = get_backend(project["project"]["sim"], load_toolchain())
    binary = build(root, project, dut, config, strict)
    return simulate(root, project, dut, config, test, seed, binary, backend,
                    run_dir(root, dut, config, test, seed), wave, timeout)
```

`simulate()` 额外返回 `seconds`、`kind`（pass/fail/crash/timeout）、`first_error`（原始行），供 triage 使用；`run()` 的返回字典保持原字段。

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | `flow/run.py` 拆 `simulate()` | `dv run` 行为与现有单测不变；`simulate()` 返回 kind/seconds/first_error |
| ② | `regress/testlist.py` | schema 校验（含未知字段报错）、config/seed/iteration 展开、去重、`--tag` 过滤 |
| ③ | `regress/triage.py` | 首个错误提取、归一化、签名、聚类 |
| ④ | `regress/runner.py` | lint 前置、串行预 build、线程池、重试、wave-on-fail、nondeterministic 标记、进度打印 |
| ⑤ | `regress/result.py` + `report.py` | `summary.json`、`history.jsonl`、`--junit`、`report.md` |
| ⑥ | `cli.py` 挂 `dv regress`；`dv wave --run-dir` | 命令面按 §2.1；退出码规则 |
| ⑦ | 文档 + 验证 | spec §7/§8/§9/§12.4 as-built、`docs/methodology.md` §5 补 triage 流程、`.agent/CONTEXT.md`、主计划 S7 标完成；`examples/minimal` 端到端；单测 |

---

## 4. 验收

- [x] `examples/minimal`：`dv regress -l regress/testlists/demo_smoke.yaml --list` 打印 4 个 job（`demo_tp01_01_dir_01`×`cfg_example`×seed1；`demo_tp01_01_rand_01`×`cfg_example`×seed 1/2/3），不 build 不跑
- [x] `dv regress -l regress/testlists/demo_smoke.yaml --jobs 4` → 4/4 PASS，退出码 0；产出 `regress/results/demo_smoke_<date>_<hash>/{summary.json,report.md}` 与各自 `runs/…/{sim.log,result.yaml}`
- [x] `--jobs 1` 与 `--jobs 4` 的 `verdict` 集合与聚类结果一致（并行不改变结论）
- [x] 负向：临时 testlist 加入 `demo_tp01_02_dir_01` → 该 job `bad`、kind=fail、退出码 1；`report.md` 聚类表出现其 UVM_ERROR 签名并给出日志路径与复现命令
- [x] `expect: fail` 变体 → 该 job `verdict=ok`，退出码 0，报告单列 expected-fail
- [x] `--only-failed <run_id>` 只重跑上次的 bad job；`--wave-on-fail` 产出波形且 `summary.json` 里 `wave` 非空
- [x] 重试：假 sim 脚本（单测）验证 `crash`/`timeout` 会重试、`fail` 不重试、`attempts` 记录完整
- [x] 非法 testlist（未知字段 / test 不存在 / config 不存在 / tier 非法 / `seeds: 0`）→ 报错退出码 1，信息指明字段与可用值
- [x] `--junit` 产出可解析的 XML（`bad` 为 failure）
- [x] `dv run` / `dv build` / `dv lint` / `dv testplan check` 行为不变；现有单测 + 新增 `tests/test_regress_*.py` 全绿
- [x] spec / methodology / CONTEXT / 主计划更新为 as-built

---

## 5. 不做（边界）

- 覆盖率收集与合并（S8）；门禁判定（S12）；formal（S9）
- 跨回归历史统计/趋势图（只留 `history.jsonl` 一行一条，不做查询工具）
- 分布式调度（LSF/Slurm）、跨机器分片；只做单机线程池
- 回归中自动 `dv sync` / `dv testplan check`（CI 单独步骤）
- 邮件/钉钉等通知；CI 通知由流水线自己读 `summary.json`
- 多 DUT 混合 testlist（一个 testlist 一个 dut）

---

## 6. 实施中修正

1. **UVM 日志格式**：实测行是 `UVM_ERROR <file>(<line>) @ <time>: <组件层次名> [<id>] <msg>`，计划里按“`@ time: <id> [<comp>]`”写的正则会把组件层次名当成 id（`examples/minimal` 的负向 case 聚类成了 `fail|uvm_test_top.env.sb|mismatch`）。改为取方括号内的 id，签名变为 `fail|DVSTACK|mismatch`。
2. **聚类字段**：`cluster` 只对 `verdict=bad` 的 job 计算，ok job 置空串，避免 `summary.json` 里出现 `pass|unknown` 噪声。
3. **`--only-failed` 与 `-l`**：给了 `--only-failed` 就不再需要 `-l`（job 从上次 `summary.json` 重建，testlist 元信息也取自该 summary）；此时 `--retries` / `--timeout` 显式传入才覆盖 job 记录里的值。
4. **波形复跑落点**：`--wave-on-fail` 的复跑放在 `<job>/wave/` 子目录，保留首次失败的 `sim.log`；报告里的看波形命令因此是 `dv wave --run-dir <job>/wave`。
5. **run_id 冲突**：同日同 testlist 重复跑会得到相同 hash，目录已存在时追加 `_r2`、`_r3`…（实测串行/并行两次对比即 `_r2`）。
6. **验收实测**：`examples/minimal` smoke 4 job（`demo_tp01_01_dir_01`×1 + `demo_tp01_01_rand_01`×seed 1/2/3）全 PASS、退出码 0；负向 testlist（3 job，2 个 `demo_tp01_02_dir_01`）退出码 1、聚类 1 簇 2 次；`expect: fail` 退出码 0；`--jobs 1` 与 `--jobs 4` 的 `(test, seed, verdict)` 集合一致；`--wave-on-fail` 落 `trace.vcd` 且 `nondeterministic=false`；JUnit `tests=3 failures=2`；非法 testlist（tier 非法 / 未知字段）退出码 1 并指明字段与可选值。单测 109 项全绿（新增 31 项）。
