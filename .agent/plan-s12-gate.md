# S12 Review 与 signoff 门禁流程 — 实施计划（as-built）

> 状态：已实施并验证（2026-12-10）｜计划：2026-12-10
> 手册：`docs/gate_guide.md`；规范：`docs/framework_spec.md` §15；as-built 偏差见 §7
> 规范：`docs/framework_spec.md` §9（命令表）、§12（testplan 唯一真源）、§13（formal）、§14（coverage）、`docs/methodology.md` §6（签核门禁）、`docs/review_checklist.md`
> 依赖：S7（regress `summary.json` 形状）、S8（coverage `summary.json` 形状）、S9（formal `summary.json` 形状）、S2（testplan `status` / `priority` / `method` / `coverage` 字段）
> 后续：无（门禁是主计划最后一个流程 story；S10 / S11 是环境样板，不依赖门禁）
> 边界：本机无 VCS / urg / Verdi / IMC，**门禁只读已有产物做判定**，不重跑、不转换格式
> 现状事实见 §6

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | 门禁的职责 | `dv gate` 是**纯检查器**：只读 `regress/results`、`formal/results`、`coverage/results` 与 `testplan/`、`signoff/<dut>.yaml`，判定 + 出报告；**不触发**任何重跑 | gate 内部依次跑 regress / formal / coverage | 重跑会让"判定"与"执行"耦合，CI 上无法对已有 run 做签核复核；也违反 S8/S9 已定的"独立命令"边界 |
| T2 | 数据来源选择 | 三个 run id 各有默认值：regress = **最近一次 tier 匹配的 run**（tier 由 `signoff/<dut>.yaml` 给，缺省 `nightly`，CLI `--tier` 覆盖）、formal = 最近一次、coverage = 最近一次；`--regress/--formal/--coverage` 显式指定。**数据源缺失即 FAIL**，不静默跳过 | 缺数据源就跳过该门禁 | 静默跳过等于签核时"没跑也算过"，与"缺口不允许被静默忽略"直接冲突 |
| T3 | 四项门禁的判定 | ① regress：tier run 全部 `verdict=ok`，且每个 **P0/P1 testpoint 至少一个 job `verdict=ok`**；② coverage：`code` 各类型 `ok`、`functional_ok`、无 `gaps`，且 **P0/P1 testpoint 登记的每条 coverage 条目都在 functional rows 里且全命中**；③ formal：`method` 含 formal 的 testpoint 的 case 全部 `verdict=ok`，`bounded_pass`/`unknown` 另按 T4；④ review：testplan 每个 testpoint 的 `status` ≥ `reviewed` | 只看三个 run 的顶层 verdict | 顶层 verdict 不含"某个 P0 testpoint 根本没进回归"和"某个 P0 coverage 条目没命中"；这两类正是签核最常漏的 |
| T4 | `bounded_pass` / `unknown` 怎么算"已注明" | formal summary 增加 `expect_explicit`（该 case 的 `expect` 是否来自 `formal/<dut>.yaml` 的 `cases.<case>.expect`，而非按 mode 缺省）；gate 规则：`status` ∈ {`bounded_pass`,`unknown`} 且 `expect_explicit=false` → 需一条 `gate: formal` 的 waiver 才通过 | 不改 S9，一律要求 waiver | 方法学要求"`bounded_pass` 已注明 depth"；显式写 `expect: bounded_pass` 本身就是注明，不该再要一张 waiver。改动是**加性**的（summary 多一个布尔字段），S9 行为不变 |
| T5 | waiver 形态 | `signoff/<dut>.yaml`（与 `formal/<dut>.yaml`、`coverage/<dut>.yaml` 同构）：`gates:`（可选，缺省四项全开）、`tier:`（缺省 nightly）、`waivers:` 列表；每条必填 `id / gate / item / reason / owner / approved_by / expires`，可选 `ticket` | waiver 单独一个文件 / 写进 testplan | 三处配置同构，用户只记一种形态；testplan 是 testpoint 真源，不塞流程数据 |
| T6 | waiver 有效性 | `expires` 必填且必须 ≥ 今天，**过期即失效并阻断**（不是降级为 warn）；`id` 唯一；`gate` 必须在四项内；未知键报错；**未被任何不达标项引用的 waiver 报 warn**（防僵尸）；引用到的 waiver 在报告里逐条列出（含到期日） | 过期只 warn | "waiver 必须可追溯（记录人、原因、到期）"是方法学原文；过期还放行等于没有到期 |
| T7 | 陈旧性 | **硬校验**：regress run 的 `testlist.sha256` 必须等于当前 testlist 文件的 sha256，否则 regress 门禁 FAIL（"回归结果不是当前 testlist 跑的"）；formal / coverage 只记录 run_id 与 `started_at`，若早于 `testplan/<dut>_testplan.yaml` 的 mtime 则 **warn**（不阻断） | 全做硬校验 / 全不做 | testlist 的 sha 已经在 regress summary 里，硬校验零成本；formal/coverage 没有可比对的指纹，mtime 只够给提示 |
| T8 | 产物 | `signoff/results/<dut>_gate_<YYYYMMDD>_<hash6>/{summary.json,report.md}` + `signoff/results/history.jsonl`；run_id 的 hash 取三个 run_id + testplan sha + `signoff/<dut>.yaml` sha + dvstack 版本 | 只出 markdown | 与 S7/S8/S9 一致：机器可读是 CI 门禁的前提 |
| T9 | 退出码 | 任一门禁 FAIL → 1；全部 PASS（含"不达标但有有效 waiver"）→ 0；`--list` → 0 | — | CI 直接用退出码阻断 |
| T10 | CLI | `dv gate [--dut --tier --regress --formal --coverage --list]`；`--list` 只打印四项门禁各取哪份数据、判定项是什么，不判定 | 更多开关 | 不新增 `--strict`（toolchain 的 `--strict` 已有全局语义，门禁不吃工具版本） |
| T11 | 示例 | 只改 `examples/minimal`：新增 `signoff/demo.yaml`（`tier: smoke`，无 waiver）；跑 `dv gate` → PASS；再分别构造"缺 coverage run""过期 waiver""testlist 改动后未重跑"三种 FAIL（临时改后恢复，sha256 核对） | 新建示例仓库 | `examples/minimal` 已有 regress/formal/coverage 三份产物，是最小可验证载体；`examples/async_fifo_formal/` 不动 |
| T12 | 顺带修正 | `templates/project/_meta/gitignore.tmpl` 补 `formal/results/`（S9 遗漏）与 `signoff/results/`；`layout.yaml` 加 `signoff` 目录 + `signoff/README.md` 模板 | 留给以后 | 同一处模板改动，一次做完 |

---

## 1. 目标

1. `dv gate` 一条命令：读 regress / formal / coverage 三份已有产物 + testplan + `signoff/<dut>.yaml`，对四项门禁逐项判定，产出 `summary.json` + `report.md`，未达标退出码非 0。
2. 门禁判定**可追溯**：每个不达标项要么指向具体对象（testpoint / coverage 条目 / case / code 类型 / testlist sha），要么指向一条 waiver（人、原因、到期）。
3. waiver 过期即阻断，不允许覆盖率缺口被静默忽略。
4. `examples/minimal` 上跑通：四项 PASS；三种典型失败（缺数据源、过期 waiver、testlist 陈旧）各能被抓住。
5. 不改动 S7/S8/S9 的判定语义；唯一加性改动是 formal summary 的 `expect_explicit`。

---

## 2. 设计

### 2.1 真源与目录

```
user repo
├── signoff/<dut>.yaml                       # 门禁设置 + waiver（提交）
├── signoff/README.md                        # dv init 渲染
├── signoff/results/<dut>_gate_<date>_<hash>/
│   ├── summary.json                         # 机器可读：四项门禁、每项判定明细、waiver 引用
│   └── report.md                            # 人读：逐门禁 PASS/FAIL/WAIVED + 不达标项 + waiver 到期
├── signoff/results/history.jsonl
└── 读取（不改写）：regress/results/<run>/summary.json、formal/results/<run>/summary.json、
    coverage/results/<run>/summary.json、testplan/<dut>_testplan.yaml、regress/testlists/<dut>_<tier>.yaml
```

### 2.2 `signoff/<dut>.yaml`

```yaml
tier: nightly                 # regress 门禁要求的 tier；缺省 nightly，CLI --tier 覆盖
gates: [regress, coverage, formal, review]   # 可选；缺省四项全开
waivers:
  - id: W-2026-001
    gate: coverage            # regress | coverage | formal | review
    item: cg_demo_tp01_01.cp_rdata_match   # 不达标对象的标识（见下表）
    reason: 负向用例未进 nightly testlist，下个迭代补
    owner: zhangsan
    approved_by: lisi
    expires: 2026-12-31       # 必填，YYYY-MM-DD；过期即失效并阻断
    ticket: BUG-1234          # 可选
```

`item` 的取值形态（由门禁项决定，gate 负责匹配）：

| gate | item 形态 | 例 |
|---|---|---|
| regress | testpoint id | `TP-demo-01.02` |
| coverage | coverage 条目名 / `code:<type>` / `functional` / `gap:<条目>` | `cg_demo_tp01_01.cp_rdata_match`、`code:toggle` |
| formal | case 名 | `demo_tp01_03_formal_01` |
| review | testpoint id | `TP-demo-01.01` |

校验（违反即报错，不静默）：`waivers` 必须是列表；每条必须含全部必填键；`id` 唯一；`gate` ∈ 四项；`expires` 必须能解析为日期；未知键报错。

### 2.3 四项门禁的判定细则

**regress**

- 取 tier 匹配的最近一次 run（按 `started_at`）；不存在 → FAIL，提示 `dv regress -l regress/testlists/<dut>_<tier>.yaml`。
- `testlist.sha256` ≠ 当前 testlist 文件 sha256 → FAIL（陈旧）。
- 任一 job `verdict != ok` → FAIL，列出 bad job（test@config#seed + kind）。
- 每个 P0/P1 testpoint 至少一个 `verdict=ok` 的 job；缺 → FAIL，item = testpoint id。

**coverage**

- 取最近一次 coverage run；不存在 → FAIL，提示 `dv regress --cov` + `dv coverage`。
- `code.<type>.ok == false` → 不达标项 `code:<type>`。
- `functional_ok == false` → 不达标项 `functional`。
- `gaps` 非空 → 每条不达标项 `gap:<coverage 条目>`。
- P0/P1 testpoint 登记的 coverage 条目未出现在 `functional` rows，或出现但 `hit != total` → 不达标项 = 该条目名。
- `unregistered` / `coverign` 只在报告里列出，不单独阻断（`coverign` 若已造成缺口，会被 gaps 抓到）。

**formal**

- 取最近一次 formal run；`testplan` 里没有 `method` 含 formal 的 testpoint → 该门禁 **n/a（PASS）**；有 formal testpoint 但没有 formal run → FAIL，提示 `dv formal`。
- 任一 case `verdict != ok` → 不达标项 = case 名。
- `status` ∈ {`bounded_pass`, `unknown`} 且 `expect_explicit == false` → 不达标项 = case 名（需 waiver 注明 depth 与理由）。

**review**

- 每个 testpoint 的 `status` 必须在 `("draft","reviewed","passing","covered","signed")` 中且 ≥ `reviewed`（按列表顺序比较）；否则不达标项 = testpoint id。
- 不改写 testplan（`signed` 由人改）。

### 2.4 waiver 匹配与失效

- 一条 waiver 只能抵消**同名 item** 的一个不达标项；`gate` 与 `item` 都要匹配。
- `expires < today` → 该 waiver 失效：它引用的不达标项**仍然 FAIL**，并在报告里标"waiver 已过期（到期日）"。
- 没有任何不达标项引用到的 waiver → warn（僵尸 waiver）。
- 报告逐条列出被引用的 waiver：`id / gate / item / owner / approved_by / expires / reason / ticket`。

### 2.5 `summary.json` 形状

```yaml
run_id: demo_gate_20261210_ab12cd
dvstack_version: …
started_at: …
dut: demo
tier: smoke
settings: signoff/demo.yaml
testplan: {path: testplan/demo_testplan.yaml, sha256: …}
sources:
  regress: {run_id: …, path: …, tier: …, testlist_sha256: …, stale: false}
  formal:  {run_id: …, path: …, config: …, started_at: …} | null
  coverage:{run_id: …, path: …, verdict: …, started_at: …} | null
gates:
  regress:  {status: pass|fail|waived|na, items: [{item, kind, detail, waiver: id|null}]}
  coverage: {…}
  formal:   {…}
  review:   {…}
waivers: [{id, gate, item, reason, owner, approved_by, expires, ticket, used: bool, expired: bool}]
warnings: [...]
verdict: pass | fail
run_dir: signoff/results/<run_id>
```

`status` 语义：`pass`（无不达标项）、`waived`（有不达标项但全部被有效 waiver 抵消）、`fail`（存在未被抵消的不达标项）、`na`（该门禁不适用，如没有 formal testpoint）。

### 2.6 代码改动清单

```
src/dvstack/gate/{__init__.py,settings.py,checks.py,runner.py,result.py,report.py}   # 新增
src/dvstack/formal/plan.py + runner.py          # 加 expect_explicit（加性）
src/dvstack/cli.py                              # dv gate 子命令 + dispatch
src/dvstack/templates/project/layout.yaml       # signoff 目录 + signoff/README.md
src/dvstack/templates/project/_meta/{signoff_README.md.tmpl,gitignore.tmpl}   # 新模板 + 补 formal/results/、signoff/results/
examples/minimal/{signoff/demo.yaml,README.md}
docs/gate_guide.md                              # 新增：门禁项、waiver 写法、报告判读、CI 接法
docs/framework_spec.md（§2/§3/§9/§11 + 新增 §15）、docs/methodology.md（§6 门禁表落 as-built）、docs/review_checklist.md
.agent/CONTEXT.md、plan-verification-framework.md、.agent/plan-s12-gate.md（as-built）
tests/test_gate.py、tests/test_formal.py（expect_explicit）、tests/test_init.py（signoff/README.md）、tests/test_flow_cli.py（dv gate）
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | 设置与 waiver | `gate/settings.py`：`signoff/<dut>.yaml` 读取与校验（必填键、id 唯一、gate 取值、expires 解析、未知键报错） |
| ② | 四项判定 | `gate/checks.py`：regress / coverage / formal / review 各自产出 `items`（不达标项 + 详情），数据源缺失与陈旧性判定 |
| ③ | waiver 匹配与报告 | `gate/runner.py` + `result.py` + `report.py`：匹配/失效/僵尸、verdict、`summary.json` / `report.md` / `history.jsonl` |
| ④ | CLI 与脚手架 | `dv gate`、`layout.yaml` 的 `signoff/`、`signoff_README.md.tmpl`、`gitignore.tmpl` 补两项 |
| ⑤ | formal 加性改动 | `expect_explicit` 进 effective settings 与 summary results；`tests/test_formal.py` 补断言 |
| ⑥ | 示例与文档 | `examples/minimal/signoff/demo.yaml` + README、`docs/gate_guide.md`、spec §15、methodology、checklist、CONTEXT、主计划 |
| ⑦ | 验证 | 单测 + 示例端到端（四项 PASS；三种 FAIL 构造后恢复并核对 sha256） |

---

## 4. 验收（已实施，2026-12-10）

- [x] `dv gate` 在 `examples/minimal`（`signoff/demo.yaml` 设 `tier: smoke`）verdict PASS，退出码 0，产出 `summary.json` + `report.md` + `history.jsonl`；三项门禁为 `waived`（示例自身三处缺口各配一条 waiver，见 §7 A1），review 为 `pass`
- [x] 缺 coverage run（临时移走 `coverage/results/`）→ coverage 门禁 FAIL，退出码 1，提示 `dv regress --cov` / `dv coverage`；恢复后回到 PASS
- [x] 过期 waiver：`W-demo-001` 的 `expires` 改成 `2020-01-01` → 仍 FAIL、报告标已过期、warnings 1；改回未来日期 → `waived`、退出码 0
- [x] testlist 陈旧：改动 `regress/testlists/demo_smoke.yaml` 后不重跑 → regress 门禁 FAIL（`run bd84db35b737 ≠ 当前 9cd703e3f820`）；恢复后 PASS，文件 sha256 与改动前一致
- [x] regress 覆盖完整性：`TP-demo-01.02`（P1，不在 smoke testlist）报"该 testpoint 在这次回归里没有任何 job"；单测另覆盖"有 job 但都不 ok"
- [x] coverage 的 P0/P1 条目：`cg_demo_tp01_01.cp_rdata_match` 1/2 bins → 报该条目不达标
- [x] formal：`bounded_pass` 且 `expect_explicit=false` → 需 waiver；`expect: bounded_pass` 显式声明 → 直接通过（单测 `test_explicit_bounded_pass_needs_no_waiver`）
- [x] review：`status: draft` / 未知值 → review 门禁 FAIL，item 为该 testpoint id（单测）
- [x] 僵尸 waiver（没有被任何不达标项引用）→ warn，不阻断（单测；示例 `--tier nightly` 时 `W-demo-001` 变僵尸）
- [x] waiver 校验：缺必填键 / 重复 id / 未知 gate / 未知键 / 非法日期 → 明确报错（单测 9 组）
- [x] `dv gate --list` 只打印数据来源与判定项，不判定、不写产物，退出码 0
- [x] 不改写任何被读取的产物：三份 `summary.json` 与 testplan 在判定前后 `shasum -c` 全 OK
- [x] 单测：`tests/test_gate.py` 26 项覆盖四项判定、数据源缺失、陈旧性、waiver 匹配/过期/僵尸、设置校验、`--list`；`tests/test_formal.py` 补 `expect_explicit`；`tests/test_init.py` 补 `signoff/README.md` 与 gitignore；`tests/test_flow_cli.py` 补三条 `dv gate` CLI 用例
- [x] 文档：`docs/gate_guide.md`、spec §15 + §2/§3/§9/§11、methodology §6/§8、review checklist §6、CONTEXT、主计划 S12 标完成
- [x] 既有单测保持全绿：全量 232 项 OK；`examples/async_fifo_formal/` 保持未跟踪、未修改

---

## 5. 不做（边界）

- 不重跑 regress / formal / coverage（门禁只读已有产物）
- 不做 waiver 的审批流（只做记录、匹配与到期检查）
- 不把门禁结论回写 testplan `status`（`signed` 由人改）
- 不出 CI 配置文件（只保证退出码与 `summary.json` 可用）
- 不做跨 dut 汇总、不做历史趋势
- 不做 UCIS / 商业工具的门禁适配（VCS / urg 仍按 S8 的后端契约占位）

---

## 6. 现状事实（本轮核对）

| # | 事实 | 证据 |
|---|---|---|
| F1 | regress `summary.json`：`run_id` / `testlist{path,sha256,dut,tier}` / `counts{jobs,ok,bad,pass,fail,crash,timeout}` / `results[]{dut,test,tp,config,seed,iteration,kind,verdict,expect,coverage,…}` / `run_dir`；另有 `regress/results/history.jsonl` | `src/dvstack/regress/runner.py` 末尾 summary 构造 |
| F2 | formal `summary.json`：`run_id` / `dut` / `config`（单值）/ `top` / `settings` / `counts{cases,ok,bad,+各 status}` / `results[]{case,tp,mode,depth,engine,expect,status,verdict,asserts,assumes,covers,traces,…]`；**不记录 `expect` 是否显式声明** | `src/dvstack/formal/runner.py:38-47,148-158`；`formal/plan.py:case_settings()` 用 `eff.get("expect") or EXPECT_BY_MODE[mode]` |
| F3 | coverage `summary.json`：`run_id` / `dut` / `configs[]` / `scope` / `exclude` / `settings` / `sources[]` / `code{type:{hit,total,pct,threshold,ok}}` / `functional[]{tp,coverage,hit,total,pct,uncovered}` / `functional_ok` / `gaps[]` / `unregistered[]` / `coverign[]` / `verdict` / `run_dir` | `src/dvstack/coverage/runner.py:200-217` |
| F4 | testplan schema：`PRIORITIES=(P0,P1,P2)`、`STATUSES=(draft,reviewed,passing,covered,signed)`、`METHODS=(dir,rand,c,formal)`、`coverage` 条目形如 `cg_<dut>_tp<nn>_<mm>[.<coverpoint>]`；`dv testplan check` 已校验取值 | `src/dvstack/testplan.py:11-15,60-100` |
| F5 | testlist 的 `sha256` = 文件文本 sha256，且写进 regress summary → 陈旧性可硬校验 | `src/dvstack/regress/testlist.py:load_testlist()`；`regress/runner.py` summary |
| F6 | 三个结果库各自独立（`regress/results`、`formal/results`、`coverage/results`），各有 `history.jsonl`，**没有任何跨库聚合** | 三个 `result.py` |
| F7 | CLI 无 `gate`；`layout.yaml` 无 `signoff` 目录；项目模板 `gitignore.tmpl` 只忽略 `build/`、`regress/results/`、`coverage/results/`、`.dv/`、波形、`__pycache__`——**漏了 `formal/results/`**（框架根 `.gitignore` 有 `**/formal/results/`） | `src/dvstack/cli.py` dispatch；`templates/project/layout.yaml`；`templates/project/_meta/gitignore.tmpl` |
| F8 | `examples/minimal` 三份产物齐备：smoke regress 4 job、formal 2 case（正向 + `expect: cex`）、coverage PASS（line 100 / toggle 39.56 / branch 100 / expr 100，functional 3/4） | 本轮 S8 收尾复核 |

---

## 7. as-built 偏差

| # | 计划 | 实现 | 理由 |
|---|---|---|---|
| A1 | T11：示例 `signoff/demo.yaml` 只写 `tier: smoke`、无 waiver，`dv gate` 四项全 PASS | 示例带三条 waiver，verdict PASS 但 regress/coverage/formal 为 `waived` | 按 T3/T4 判定，示例自身有三处真实缺口：P1 的 `TP-demo-01.02` 不在 smoke testlist、P0 条目 `cp_rdata_match` 只有 1/2 bins、formal 只有 depth 20 的 `bounded_pass`。备选（把负向 case 加进 smoke testlist）会改动 S7/S8 已验证的回归与覆盖率数字，未采用 |
| A2 | T3：regress 要求"每个 P0/P1 testpoint 至少一个 ok job" | 只对含 `dir`/`rand`/`c` 方法的 testpoint 要求；只含 `formal` 的不要求 | 纯 formal testpoint 永远不会出现在回归里，按原话实现会永远报缺；这类 testpoint 由 formal 门禁核对 |
| A3 | §2.2 item 形态表只列四类可 waiver 的 item | `kind: source`（数据源缺失）与 `kind: stale`（testlist 陈旧）显式不可 waiver | 没有可核对的产物就无从签核；计划表里本来也没给这两类的 item 形态 |
| A4 | T4：`expect_explicit` = 是否来自 `cases.<case>.expect` | 同上，另把 CLI 覆盖（`overrides.expect`）也算显式；`defaults.expect` 不算 | 按计划字面只认 case 级；副作用是显式 `expect` 会覆盖 mode 缺省，对混用 `--mode prove/cover` 的 case 建议用 waiver（已写进 `docs/gate_guide.md` §5） |
| A5 | §2.5 summary 形状：顶层 `sources` | 数据源放在 `gates.<name>.source`；另加 `gates_enabled` / `gates_disabled` / `testplan.testpoints` 与 item 上的 `waived` / `waiver_expired` | 未启用门禁要能与 `na` 区分；waiver 是否生效、是否过期要能机器判读 |
| A6 | T8：run_id hash = 三个 run_id + testplan sha + signoff sha + 版本 | 另纳入 `tier` | tier 改变判定口径，同输入不同 tier 不该撞同一个 hash |
| A7 | T10：`--list` 只打印"各取哪份数据、判定项是什么" | `--list` 直接打印当前判定项（含数据源缺失），不写产物、退出码恒 0 | 判定项本身就是"将要判定什么"；不落盘、不改退出码即满足"不判定"的原意 |
| A8 | §2.3 formal 只列 `verdict != ok` 与 `bounded_pass/unknown` 两类 | 新增 `formal_missing`（testplan 里的 formal case 不在这次 run 里） | "case 全部 verdict=ok"必须先确认 case 在 run 里，否则 `-t` 子集 run 会被当成全量通过 |
| A9 | 验收："把某个 P0/P1 testpoint 的 case 从 testlist 去掉"在示例上验证 | 该场景由单测覆盖；示例侧只验证了 testlist 陈旧 | 在示例上改 testlist 会同时触发陈旧（sha 变化），两条混在一起看不出覆盖完整性单独生效 |
