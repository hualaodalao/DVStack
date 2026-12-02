# S2 方法学总纲与 testplan/testcase 规范 — 实施计划（供 Review）

> 状态：已完成 ｜ 日期：2026-12-02
> 规范文档：`docs/framework_spec.md`（落地后新增 §12 testplan/coverage 追溯）
> 依赖：S1（已完成）

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 影响 |
|---|---|---|---|---|
| T1 | testplan 源格式 | **YAML 为源**（`testplan/<dut>_testplan.yaml`），`dv testplan md` 渲染 Markdown 供 review | Markdown 为主，人工维护 | S8 覆盖率关联、S12 门禁、`dv testplan check` 都要机器可读；Markdown 为主则 S8 只能靠人 |
| T2 | case 归属 | testplan 显式列出 case 名；`dv testplan check` 校验文件存在，`dv lint` 反查 `tests/` 中未登记的 case（孤儿） | 只从 tests/ 目录按 TP ID 反查 | 显式列出便于 review；反查避免漏登记，两者都做 |
| T3 | coverage 与 testpoint 关联 | covergroup 命名 `cg_<dut>_tp<nn>_<mm>`，coverpoint 名在 testplan 中登记为 `coverage:` 列表 | 注解/属性 | S8 解析覆盖率报告按名字对账，不依赖工具特定 API |

---

## 1. 目标

1. 方法学总纲：验证层级、两级复用、分层混合、回归 tier、追溯链、签核门禁概览。
2. 可填写的 testplan 模板 + schema，`dv testplan check` 校验、`dv testplan md` 渲染。
3. testcase 编写规范（directed / constrained-random / C-driven / formal）与 testlist 最小 schema。
4. testplan / env / code review checklist。

非目标：testlist 运行（S7）、覆盖率解析（S8）、门禁实现（S12）。

---

## 2. testplan schema（定稿写入 spec §12）

`testplan/<dut>_testplan.yaml`：

```yaml
dut: workerbee
version: 0.1
features:
  - id: F1
    name: AXI 写通道
    desc: …
    testpoints:
      - id: TP-workerbee-01.01          # <nn> 按顺序编号，<mm> 在 feature 内编号
        desc: 突发写 256B 对齐
        priority: P0                     # P0 签核必需 / P1 重要 / P2 补充
        method: [rand]                   # dir | rand | c | formal，可多值
        cases: [workerbee_tp01.01_rand_01]
        coverage:                        # 可选：登记 covergroup/coverpoint
          - cg_workerbee_tp01_01.burst_len
        configs: [cfg_wide, cfg_narrow]  # 缺省=全部
        status: draft                    # draft | reviewed | passing | covered | signed
```

硬规则（`dv testplan check`）：
1. `dut` 必须在 `dv.toml` `project.duts` 中
2. testpoint ID 唯一且符合 `TP-<dut>-<nn>.<mm>`；case 名符合 `<dut>_<tp>_<kind>_<nn>` 且 kind ∈ method
3. case 文件存在于 `tests/<dut>/<kind>/`；`tests/` 中存在但未登记的 case 报 orphan
4. `coverage` 项的 covergroup 名符合 `cg_<dut>_tp<nn>_<mm>` 且与所属 testpoint 一致
5. `configs` 引用的 config 必须存在于 `tb/<dut>/configs/`

标识符形式：testpoint ID `TP-workerbee-01.01` 对应标识符 `tp01_01`（用于 case 名、covergroup 名）。

testlist 最小 schema（S7 实现，此处定稿以便 S2 模板登记）：

```yaml
dut: workerbee
tier: smoke                              # smoke | nightly | weekend
defaults: {configs: all, seeds: 1}
tests:
  - test: workerbee_tp01.01_rand_01
    tp: TP-workerbee-01.01
    configs: [cfg_wide]
    seeds: 5
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | `docs/methodology.md` | 验证层级（unit/subsystem/SoC）、两级复用、分层混合（UVM 收敛 + C golden + formal 证小）、回归 tier 定义、追溯链 testplan→case→coverage→signoff、流程图 |
| ② | testplan 模板 + schema | `src/dvstack/templates/testplan/testplan.yaml.tmpl`（含 1 个 feature / 2 个 testpoint 示例）；`dv init` 生成 `testplan/<dut>_testplan.yaml`；`regress/testlists/<dut>_smoke.yaml` 示例 |
| ③ | testcase 编写规范 | `docs/testcase_guide.md`：四类 case 的结构、必须继承 dvstack 基类、自检要求（scoreboard + `DV_RESULT`）、seed/config 由 dv 传不写字面量、命名、一个 case 文件模板 `templates/testcase/<kind>_test.sv.tmpl` |
| ④ | review checklist | `docs/review_checklist.md`：testplan review（feature 完整性、每 testpoint 有 method/priority/cases、无孤儿）、env review（hook-only、active/passive、scoreboard 检查项）、code review（命名、无 plusarg 字面量、无硬编码路径、序列经 virtual sequencer） |
| ⑤ | `dv testplan check` / `dv testplan md` | `src/dvstack/testplan.py`：加载 schema、执行 §2 五条规则、渲染 Markdown（feature 表 + testpoint 表 + 统计：按 priority/method/status 计数） |
| ⑥ | 验证与文档 | 单测：空模板 check 通过、重复 ID / 不存在 case / orphan / 错 covergroup 名 各被抓到；`dv init` demo 渲染；spec 新增 §12；主计划 S2 标完成 |

---

## 4. 验收（全部通过 2026-12-02）

- [x] `dv init` 生成 `testplan/<dut>_testplan.yaml`、`regress/testlists/<dut>_smoke.yaml` 与示例 case
- [x] `dv testplan check` 对模板通过（1 条 WARN：TP-01.02 无 case）；重复 ID、case 缺失、kind 不匹配、跨 testpoint、孤儿、未识别文件、coverage 名错、config 缺失、priority 非法、testlist 引用错、dut 错 各被抓到
- [x] `dv testplan md` 输出 Markdown 表，含 priority/method/status 统计
- [x] `docs/methodology.md`、`docs/testcase_guide.md`、`docs/review_checklist.md`
- [x] 单测 18/18（S1 4 + S2 14）；spec §12 新增，§6 hook 补 `run_test_sequence`，主计划 S2 标完成

实现偏差：check 比 plan 多两条规则（feature id 唯一；testlist 引用校验），都是低成本且直接服务追溯链；配置 id 以文件名 stem 为准。

---

## 5. 已定事项

- T1 testplan 以 YAML 为源，`dv testplan md` 为派生视图不提交
- T2/T3 按建议执行

---

## 6. 依赖

S1。后续 S7 读 testlist schema、S8 读 coverage 命名、S12 读 status。
