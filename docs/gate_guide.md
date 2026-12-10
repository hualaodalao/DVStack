# dv gate 使用指南

`dv gate` 是签核门禁：读 regress / coverage / formal 已有的 `summary.json`、testplan 与 `signoff/<dut>.yaml`，对四项门禁逐项判定，出 `summary.json` + `report.md`。

它是**纯检查器**：不重跑任何工具、不改写任何被读取的产物。判定与执行分开，CI 上可以对已有 run 反复复核，签核结论也能事后重放。

---

## 1. 环境

不需要仿真器、波形工具或 sby。`dv gate` 只读文件，因此 `project.sim = vcs`、本机没有 verilator 时同样能跑。

---

## 2. 五分钟跑通

`examples/minimal` 已有 regress / coverage / formal 三份产物与 `signoff/demo.yaml`：

```bash
cd examples/minimal
dv gate --list          # 只看四项门禁各取哪份数据、有哪些判定项，不写产物
dv gate                 # 判定 + 出报告，退出码 0/1
```

终端输出（示例自带三条 waiver，见 §3.2）：

```
  FAIL regress: TP-demo-01.02 — P1 testpoint 在这次回归里没有任何 job      # 没有 waiver 时才会出现
gate: demo_gate_20261210_aafd16: PASS — regress=waived coverage=waived formal=waived review=pass
  waivers 3 used / 3 total, warnings 0
  summary: …/signoff/results/demo_gate_20261210_aafd16/summary.json
  report:  …/signoff/results/demo_gate_20261210_aafd16/report.md
```

`report.md` 依次是：结论与门禁状态、数据来源表、逐门禁不达标项（项 / 类型 / 说明 / waiver）、waiver 清单（含到期与是否被引用）、warnings。

---

## 3. 你要写什么

### 3.1 `signoff/<dut>.yaml`

```yaml
tier: nightly                              # regress 门禁要求的 tier；缺省 nightly，CLI --tier 覆盖
gates: [regress, coverage, formal, review] # 可选；缺省四项全开
waivers:
  - id: W-2026-001
    gate: coverage                         # regress | coverage | formal | review
    item: cg_demo_tp01_01.cp_rdata_match   # 不达标对象的标识，见 §3.3
    reason: 负向用例未进 nightly testlist，下个迭代补
    owner: zhangsan
    approved_by: lisi
    expires: 2026-12-31                    # 必填，YYYY-MM-DD；过期即失效并阻断
    ticket: BUG-1234                       # 可选
```

文件不存在时按缺省运行（tier `nightly`、四项全开、无 waiver）。校验违反即报错，不静默：`waivers` 必须是列表、每条必填键齐全、`id` 唯一、`gate` 在四项内、`expires` 能解析为日期、未知键报错。

### 3.2 waiver 的语义

- 一条 waiver 只抵消**同名 item** 的不达标项，`gate` 与 `item` 都要匹配。
- `expires < today` 即失效：它引用的不达标项**仍然 FAIL**，报告里标"已过期（到期日）"。
- 没有任何不达标项引用的 waiver 报 warn（僵尸 waiver），不阻断。
- **数据源缺失**（`kind: source`）与 **testlist 陈旧**（`kind: stale`）不可 waiver：没有可核对的产物就无从签核。

`examples/minimal/signoff/demo.yaml` 的三条 waiver 对应示例自身的三处真实缺口：负向用例不进 smoke testlist、`mismatch` bin 只由该负向用例命中、formal 只有 depth 20 的有界通过。

### 3.3 `item` 的取值形态

| gate | item 形态 | 例 |
|---|---|---|
| regress | testpoint id | `TP-demo-01.02` |
| coverage | coverage 条目名 / `code:<type>` / `functional` / `gap:<条目>` | `cg_demo_tp01_01.cp_rdata_match`、`code:toggle` |
| formal | case 名 | `demo_tp01_03_formal_01` |
| review | testpoint id | `TP-demo-01.01` |

不可 waiver 的两类：`regress:<tier>`（没有该 tier 的 run）、`regress:<testlist 路径>`（testlist 已改动）。

---

## 4. 命令面

| 命令 | 作用 |
|---|---|
| `dv gate` | 判定四项门禁，写 `signoff/results/<run_id>/{summary.json,report.md}` 与 `history.jsonl` |
| `dv gate --list` | 只打印数据来源与判定项，不判定、不写产物、退出码 0 |
| `dv gate --dut <dut>` | 多 dut 仓库里指定 dut（缺省取 `dv.toml` 的唯一 dut） |
| `dv gate --tier smoke\|nightly\|weekend` | 覆盖 `signoff/<dut>.yaml` 的 `tier` |
| `dv gate --regress <run_id>` | 指定 regress run（必须是同 dut 同 tier，否则报错） |
| `dv gate --formal <run_id>` / `--coverage <run_id>` | 指定 formal / coverage run |

数据源缺省：regress = 最近一次 tier 匹配的 run，formal / coverage = 最近一次 run（都按 `started_at`）。run id 不存在直接报错，不静默回退。

---

## 5. 判定语义

**regress**

- `testlist.sha256` 必须等于当前 testlist 文件的 sha256，否则 FAIL（这次回归不是当前 testlist 跑的）。
- 任一 job `verdict != ok` → 不达标项按 testpoint 汇总（detail 列出 `test@config#seed kind=… expect=…`）。
- 每个含 `dir` / `rand` / `c` 方法的 P0/P1 testpoint 至少一个 `verdict=ok` 的 job；只含 `formal` 的 testpoint 归 formal 门禁。

**coverage**

- `code.<type>.ok == false` → `code:<type>`；`functional_ok == false` → `functional`；`gaps` 每条 → `gap:<条目>`。
- P0/P1 testpoint 登记的 coverage 条目不在 `functional` rows、或出现但 `hit != total` → 该条目名（已进 `gaps` 的条目不重复报）。
- `unregistered` / `coverign` 由 `dv coverage` 的报告负责，门禁不重复阻断。

**formal**

- testplan 没有 `method` 含 formal 的 testpoint → 该门禁 `na`。
- case 不在这次 run 里 → `formal_missing`；`verdict != ok` → `formal_case`。
- `status ∈ {bounded_pass, unknown}` 且 `expect_explicit == false` → `formal_undeclared`，需 waiver 注明 depth 与理由。
  想免 waiver 就在 `formal/<dut>.yaml` 的 `cases.<case>` 显式写 `expect:`——注意显式 `expect` 会覆盖 mode 缺省，
  对同一 case 混用 `--mode prove` / `--mode cover` 时会与固定 expect 不符，这种情况用 waiver 更合适。

**review**

- 每个 testpoint 的 `status` 必须合法且 ≥ `reviewed`；`draft` 与未知值都不达标。门禁不回写 testplan（`signed` 由人改）。

**status 与退出码**

门禁 `status` ∈ `pass`（无不达标项）/ `waived`（有不达标项但全部被有效 waiver 抵消）/ `fail` / `na`。
`verdict = 所有已启用门禁 ∈ {pass, waived, na}`，退出码 0 / 1。

陈旧性：regress 用 testlist sha256 硬校验；formal / coverage 没有可比对的指纹，若 run 的 `started_at` 早于 testplan 的 mtime 只给 warn。

---

## 6. 常见报错与处理

| 现象 | 原因 | 处理 |
|---|---|---|
| `FAIL regress: regress:nightly — 没有 dut=… tier=nightly 的 regress run` | 该 tier 没跑过回归 | `dv regress -l regress/testlists/<dut>_nightly.yaml`，或用 `--tier` / `signoff/<dut>.yaml` 换成已有 tier |
| `FAIL regress: regress:<testlist> — testlist 已改动（run … ≠ 当前 …）` | 回归结果不是当前 testlist 跑的 | 重跑 `dv regress` |
| `FAIL coverage: coverage — 没有 coverage run` | 没有 `dv coverage` 产物 | `dv regress --cov` 后 `dv coverage` |
| `FAIL formal: <case> — status=bounded_pass（depth=20）不是显式声明的 expect` | 有界通过未注明 | `formal/<dut>.yaml` 的 `cases.<case>` 写 `expect: bounded_pass`，或加 waiver 注明 depth 与理由 |
| `FAIL formal: <case> — 该 case 不在这次 formal run 里` | 最近一次 formal run 是 `-t` 子集 | 重跑全量 `dv formal --config <cfg>` |
| `FAIL review: <tp> — status=draft，签核要求至少 reviewed` | testplan 未评审 | 评审后改 testplan `status` |
| `error: regress run 'x' 是 dut=… tier=…` | `--regress` 指定的 run 与本次 dut/tier 不符 | 换 run id 或改 `--tier` |
| `error: signoff/<dut>.yaml: waivers[0].expires 必须是 YYYY-MM-DD` | waiver 字段非法 | 按 §3.1 补全 |
| `warnings: waiver W-… 没有对应的不达标项（僵尸 waiver，建议删除）` | waiver 引用不到任何不达标项 | 删除或等缺口出现 |

---

## 7. 契约附录

### 7.1 产物路径

```
signoff/results/<dut>_gate_<YYYYMMDD>_<hash6>/
├── summary.json     # 机器可读：gates.<name>.{status,note,source,items[]}、waivers[]、warnings、verdict
└── report.md        # 人读
signoff/results/history.jsonl   # 每次一行：run_id、started_at、dut、tier、gates、verdict、waivers_used、warnings
```

`run_id` 的 hash 取三个数据源 run_id + tier + testplan sha256 + `signoff/<dut>.yaml` sha256 + dvstack 版本；同输入重跑会加 `_r2` / `_r3` 后缀，不覆盖旧结论。

### 7.2 不改写被读取的产物

regress / formal / coverage 的 `summary.json`、testplan、testlist 在判定前后 sha256 不变；`dv gate` 只在 `signoff/results/` 下写。

### 7.3 参考例子

`examples/minimal/signoff/demo.yaml`（`tier: smoke` + 三条 waiver）与 `examples/minimal/README.md` 的 `dv gate` 行。
