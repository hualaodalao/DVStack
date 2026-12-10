# S8 覆盖率收敛与签核中枢 — 实施计划（as-built）

> 状态：已实施并验证（2026-12-10，Verilator 5.050 + verilator_coverage 5.050）｜计划：2026-12-10
> 规范：`docs/framework_spec.md` §3（user repo 目录）、§9（命令表）、§12（testplan 唯一真源）、§14（coverage as-built）、`docs/methodology.md`（签核门禁）、`docs/review_checklist.md`
> 依赖：S7（`regress/runner.py` 并行调度与 `summary.json` 形状）、S2（testplan `coverage` 字段与 `cg_<dut>_tp<nn>_<mm>` 命名）、S6（`flow/filelist.py`、`flow/build.py`、`toolchain.yaml`、产物目录约定）
> 后续：S12（signoff gate 汇总覆盖率结论 + waiver）、S10（参考 subsystem 端到端含覆盖率）
> 证据：本轮 Verilator 5.050 + `verilator_coverage` 实测见 §6（spike 产物已清理，仓库状态未变）
> 边界：本机无 VCS / urg / Verdi / IMC，**UCIS 与 VCS 收敛路径不实现**（与 S9 商业 FPV 同策略），只留 `toolchain.yaml` 占位与文档说明
> 手册：`docs/coverage_guide.md`；与计划的偏差见 §7

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | 范围 | 只做 **Verilator 路径**：`--coverage` 收集 → dv 自解析 `.dat` → 合并 / scope 过滤 / testplan 关联 / 阈值 / 报告；`verilator_coverage` 只用于工具原生产物（`--write-info` 出 lcov、`--annotate` 出源码标注），dv 的统计与关联不依赖它的文本输出。VCS / urg / UCIS 不实现 | 同时写 VCS + UCIS 转换 | 本机无 VCS/urg，写未验证代码违反"不把未验证项留给用户裁决"；主计划任务⑤"对接 VCS/Verdi"改为 toolchain 占位 + 后端契约（§2.8）+ 文档 |
| T2 | 数据通路（**最大取舍之一**） | dv **自己解析 / 合并 / 过滤** `.dat`（`C '<fields>' <count>`，字段 `\x01` 分隔、`\x02` 键值分隔），不依赖 `verilator_coverage` 的文本报告 | 用 `verilator_coverage --report summary,hier` 的文本输出 | 实测：`--report` 只有文本、**没有按文件过滤的能力**（`--filter-type` 只能按覆盖类型），而签核必须把 UVM 源（实测占 31041 点中的绝大部分、146 个文件）排除在统计外；`.dat` 格式简单稳定，且 dv 需要 per-point 数据做缺口分析 |
| T3 | 收集开关与 build 变体 | 默认**关闭**（保持 S6/S7 已验证路径逐字节不变）；`dv build/run/regress --cov` 或 `dv.toml [coverage] enabled = true` 打开；coverage 构建落在独立变体目录 `build/<dut>/<cfg>/cov/`（独立 `files.f` / `obj_dir` / `.build_stamp`），避免与普通构建互相失效重编 | ① 永远带 `--coverage` 编译；② 同目录双二进制 | 实测含 `--coverage` 的 UVM 全量构建 44.7s、不含 45.0s，编译开销可忽略；但默认开启会改动已验证的编译/运行路径，且仿真期有插桩开销；独立变体目录让"开/关 coverage"不互相 thrash |
| T4 | 写出机制（**最大取舍之二**） | dv 生成 `dvstack_cov.cpp`（DPI）+ 把写出并入 `dvstack_exit.sv` 的**同一个 final 块**（在 `_exit` 之前显式写）：`initial` 里 `dvstack_cov_register(path)`（设 `VerilatedContext::coverageFilename(path)` + `Verilated::addExitCb`），`final` 里 `dvstack_write_coverage(path)`；plusarg `+DV_COV=<abs path>` | ① 只靠 `+verilator+coverage+file+`；② 独立 bind 模块的 final；③ 去掉 `_exit` 钩子 | 实测三条退出路径行为不同：正常 `$finish` 由 main 写**默认 `coverage.dat`（落在 cwd=repo root，会污染仓库根）**；`$fatal`（FAIL / 断言失败）**不执行 final**，只跑 `Verilated::runExitCallbacks()`；`final` + `_exit` **绕过一切回调与 main 写出**。三者必须都覆盖；且 `final` 块执行顺序不可依赖，所以写出必须与 `_exit` 放在同一个 final |
| T5 | 采集内容 | `verilator --coverage`（全开：line / toggle / branch / expr / user / covergroup / fsm），不加细粒度开关 | 逐项 `--coverage-line/-toggle/-user` | 全开最简单且缺口分析需要全类型；细粒度开关留给 `coverage/<dut>.yaml` 的 scope/exclude 表达，不扩 CLI |
| T6 | functional coverage 载体与 Verilator 限制 | 允许三种载体：① UVM class 内 `covergroup ... with function sample(...)`（coverpoint **只能引用 sample 参数或 module 级信号**）；② module 级 covergroup；③ 带 label 的 `cover` / `cover property (@(posedge clk) expr)`。dv 在 coverage 构建后扫描 `build.log` 的 `%Warning-COVERIGN` 并打印 warn | 沿用现状（coverpoint 引用 class 成员） | 实测：coverpoint 引用**外层 class 成员**时 Verilator 5.050 整组忽略（只给 `%Warning-COVERIGN ... ignoring covergroup`），当前 `examples/minimal` 的 `cg_demo_tp01_01` 因此**完全没有数据**；`cover property` 带 `disable iff` 触发 5.050 内部错误（`V3Localize.cpp:203: AstVarRef not under function`），文档需明确禁止 |
| T7 | testplan 关联 | 沿用 S2 已有 `coverage: [cg_<dut>_tp<nn>_<mm>[.<coverpoint>]]`（`testplan.py` 已校验）；dat 侧 covergroup 点 `h = <cg>.<cp>.<bin>`（class 内 covergroup 名字被改写为 `__vlAnonCG_<cg>`，需归一化去前缀），user 点 `h = <inst>.<label>`、`o = <label>` | 改 testplan schema | 不动 S2 已验证的 schema；归一化规则简单且可单测 |
| T8 | scope | 默认只统计 **design**（`[[design]]` filelist 展开出的文件）；`coverage/<dut>.yaml` 的 `scope:` 可加 `tb` / `components`；UVM / uvm_lib **永远排除**；另有 `exclude:` 正则 | 统计全部文件 | 签核对象是 DUT；UVM 噪声必须排除（实测 7MB dat 里绝大多数是 UVM 源） |
| T9 | 合并策略 | 内部模型把 `f` 归一化为 **repo 相对路径**后作为 point key（跨机器 / CI 可合并）；默认只合并**同一 config** 的 run，`--all-configs` 才跨 config（不同 `params:` 编译出的点集不同，求和会失真，报告给 warn）；输出**两份** dat：`merged.dat`（全量，供工具浏览 / 再合并）与 `scoped.dat`（签核口径子集），都用 repo 相对路径，并以 repo root 为 cwd 调 `verilator_coverage`（实测 annotate 能按相对路径找到源文件） | 直接 `verilator_coverage --write merged.dat a.dat b.dat` | 自合并才能做 scope 过滤、路径归一化与缺口归因；实测 `verilator_coverage --write` 的合并语义就是同 key 计数相加，与 dv 实现一致（产物分工见 T15） |
| T10 | 阈值与签核判定 | `coverage/<dut>.yaml`（与 S9 `formal/<dut>.yaml` 同构）：`thresholds: {line, toggle, branch, expr, functional}`；`dv coverage` 全达标且无 testplan 缺口 → 退出 0，否则 1；waiver 留给 S12 | 阈值写进 `dv.toml` 或 testplan | 与 S9 结构一致，用户只需记一种配置文件形态；waiver 属 S12 范围，S8 只报缺口 |
| T11 | 与 regress / run 的关系 | `dv regress --cov` 收集（每个 job 的 run dir 写 `coverage.dat`，`summary.json` 的 `results[]` 加 `coverage` 字段）；合并 / 关联 / 报告由**独立命令** `dv coverage` 完成，产物在 `coverage/results/<run_id>/`；不改 S7 的 pass/fail 判定语义 | 把覆盖率并入 `dv regress` 报告 | 与 S9 同样的边界：覆盖率是签核维度，不该影响回归判定；独立命令也方便对历史 run 或手工 dat 重新出报告 |
| T12 | 示例 | 只改 `examples/minimal`：`demo_coverage` 的 covergroup 改写为 `with function sample()` 形态（可被采集），加 `coverage/demo.yaml`，testplan 已有两条 coverage 条目；**不新建示例仓库** | 新建 `examples/coverage_minimal` | `examples/minimal` 已具备 design/tb/testplan/regress 全链路，是最小改动就能验证"回归 → 覆盖率 → testplan 关联"的载体；`examples/async_fifo_formal/` 不动 |
| T13 | 报告与产物 | `coverage/results/<dut>_<date>_<hash>/{merged.dat, summary.json, report.md, annotate/}` + `coverage/history.jsonl`；`summary.json` 形状对齐 S7（`run_id` / `dvstack_version` / 计数 / 明细），便于 S12 汇总 | 只出 markdown | S12 要做 gate，机器可读是前提 |
| T14 | 构建期告警 | coverage 构建后扫 `build.log`：出现 `%Warning-COVERIGN` → 打印 warn（"covergroup 被 Verilator 忽略"）并把涉及的 covergroup 名字带进 `dv coverage` 报告的"未采集"缺口 | 静默 | 这是唯一能可靠发现"functional coverage 静默失效"的地方（纯文本 lint 无法判断 coverpoint 引用的是不是外层 class 成员） |
| T15 | 产物形态（**用户要求**） | dv **同时产出工具原生 DB 与自有报告**：per-run `coverage.dat` 由仿真写出、dv **绝不改写**；`merged.dat`（**全量**合并，含 UVM/tb/design 全部点，供工具浏览与再合并）、`scoped.dat`（scope/exclude 过滤后的签核子集）、`coverage.info`（lcov，`verilator_coverage --write-info`）、`annotate/`；dv 自有的 `summary.json` / `report.md` 只做工具不做的那部分（scope 口径、阈值判定、testplan 关联、缺口） | 只出 dv 自有报告；或把 per-run dat 裁剪后再合并 | 换商业工具（VCS/Verdi）后，db merge 与查阅由工具自己完成，dv 只需补 testplan 对应；全量 `merged.dat` 不能丢 UVM/tb 点，否则工具侧浏览缺内容 |
| T16 | 后端契约 | `Backend` 现在就加覆盖率接口（编译/运行开关、per-run DB 路径、合并、点列表提取），Verilator 实现；VCS 按同一契约留占位并在 `dv coverage` 下明确报"未实现" | 为 VCS 写未验证实现；或等将来再改报告结构 | 与 T1 一致（不写未验证代码），但契约先定死，将来接 VCS 只补实现、不动 dv 的报告与关联逻辑（详见 §2.8） |

---

## 1. 目标

1. `dv build/run/regress --cov` 一条开关：Verilator 带 coverage 编译，**每条退出路径**（PASS / FAIL `$fatal` / 未跑到 report_phase）都把 `coverage.dat` 写到 run dir。
2. `dv coverage` 一条命令：合并 run 的 dat → scope 过滤（默认只 design）→ code 覆盖率分类统计 → functional coverage 关联 testplan → 缺口分析 → 阈值判定 → `summary.json` + `report.md`（+ 可选 `annotate/`）。
3. functional coverage 与 testplan 的 `coverage:` 条目**双向对账**：声明了但没数据 = 缺口（阻断）；有数据但没登记 = warn（不静默）。
4. 阈值、scope、exclude 全部由 `coverage/<dut>.yaml` 配置；未达标退出码非 0。
5. `examples/minimal` 上跑通：回归 4 job → 合并 → 报告里 design 的 code 覆盖率与 `cg_demo_tp01_01.cp_addr` / `.cp_rdata_match` 的 bin 命中；阈值调高/调低分别得到 FAIL/PASS。
6. 产物**同时**给工具与给人：per-run 原生 DB 原样保留，全量 `merged.dat` / 签核子集 `scoped.dat` / lcov `coverage.info` / `annotate/` 都可被 `verilator_coverage`（以及将来的 VCS/Verdi）直接打开与再合并；dv 自有报告只补工具做不到的 scope 口径、阈值判定与 testplan 关联。

---

## 2. 设计

### 2.1 真源与目录

```
user repo
├── coverage/<dut>.yaml                    # 覆盖率设置：scope / thresholds / exclude
├── build/<dut>/<cfg>/cov/                 # coverage 构建变体：files.f、obj_dir、.build_stamp、
│                                          #   dvstack_cov.cpp、dvstack_wave.sv、dvstack_exit.sv、build.log
├── regress/results/.../<test>_s<seed>/coverage.dat   # 每个 job 的原生 dat（仿真自己写，dv 不改写）
└── coverage/results/
    ├── <dut>_<date>_<hash>/
    │   ├── merged.dat        # 全量合并（工具原生）：verilator_coverage / 后续商业工具可直接读、可再合并
    │   ├── scoped.dat        # scope/exclude 过滤后的签核子集（dv 统计与 annotate 的输入）
    │   ├── coverage.info     # lcov（verilator_coverage --write-info），跨工具/CI 通用
    │   ├── annotate/         # 可选：verilator_coverage --annotate（基于 scoped.dat）
    │   ├── summary.json      # dv 自有：统计 / 阈值 / testplan 关联 / 缺口
    │   └── report.md         # dv 自有：人读报告
    └── history.jsonl
```

`coverage/` 已在项目 `layout.yaml` 中；`.gitignore` 只忽略 `coverage/results/`（as-built 偏差见 §7 A5）。

### 2.2 `coverage/<dut>.yaml`

```yaml
scope: [design]              # design | tb | components；uvm / uvm_lib 永远排除
exclude: []                  # 文件正则，命中即不计入（如 [".*_sva_bind\\.sv$"]）
thresholds:
  line: 90
  toggle: 80
  branch: 80
  expr: 70
  functional: 100            # testplan coverage 条目的 bin 命中率
```

缺省值：`scope: [design]`、thresholds 全部 `null`（不判定，只统计）、`functional: 100`。文件不存在时按缺省运行并在报告里注明"未配置阈值"。

### 2.3 build 变体与生成源

`flow/build.py` 增加 `cov: bool`：

- `build_dir(root, dut, config, cov)` → `build/<dut>/<cfg>/cov`（`cov=False` 时与现状完全一致）；
- 生成 `dvstack_cov.cpp`（仅 cov 变体）；
- `exit_source(top, cov)` 在 cov 变体下生成带 coverage 写出的版本；
- `build_cmd` 追加 `--coverage` 与 `dvstack_cov.cpp` 路径（**必须**与 `--coverage` 同进同出：无 `--coverage` 时 `VerilatedCov::write` 链接失败，已实测）；
- 构建后扫 `build.log` 的 `%Warning-COVERIGN`。

`dvstack_cov.cpp`（dv 生成）：

```cpp
#include "verilated.h"
#include "verilated_cov.h"

#include <string>

static std::string g_path;

static void dvstack_cov_exit_cb(void*) { VerilatedCov::write(g_path); }

extern "C" void dvstack_cov_register(const char* path) {
    g_path = path;
    Verilated::threadContextp()->coverageFilename(path);   // 正常 $finish 路径也写到目标文件
    Verilated::addExitCb(dvstack_cov_exit_cb, nullptr);    // $fatal / $stop 路径
}

extern "C" void dvstack_write_coverage(const char* path) {
    VerilatedCov::write(std::string(path));               // final + _exit 路径（绕过所有回调）
}
```

`dvstack_exit.sv`（cov 变体，写出与 `_exit` 在**同一个 final**，顺序固定）：

```systemverilog
module dvstack_exit;
  import dvstack_pkg::dvstack_metrics;
  import "DPI-C" function void _exit(input int status);
  import "DPI-C" function void dvstack_cov_register(input string path);
  import "DPI-C" function void dvstack_write_coverage(input string path);
  string cov_file;
  initial begin
    if (!$value$plusargs("DV_COV=%s", cov_file)) cov_file = "coverage.dat";
    dvstack_cov_register(cov_file);
  end
  final begin
    dvstack_write_coverage(cov_file);
    if (dvstack_metrics::exit_status >= 0) begin
      $dumpflush;
      $fflush;
      _exit(dvstack_metrics::exit_status);
    end
  end
endmodule
bind <top> dvstack_exit u_dvstack_exit();
```

`flow/run.py::simulate()` 在 cov 模式下加 `+DV_COV=<run_dir>/coverage.dat`（run dir 已 `mkdir`，避免 `+verilator+coverage+file+` 那种"目录不存在即 rc=1"的坑），并在返回 dict 里带 `coverage` 路径；`regress/runner.py` 把它写进 `results[]`。

### 2.4 dat 解析、归一化与合并（`src/dvstack/coverage/dat.py`）

- 行格式：`C '<payload>' <count>`；`payload` 按 `\x01` 切成 `key\x02value` 对；`#` 开头为注释（首行 `# SystemC::Coverage-3`）。
- 已知字段：`t`(类型) `f`(文件) `l`(行) `n`(列) `page`(`v_<type>/<module>`) `o`(点名) `h`(层次) `bin`(covergroup bin) `S`(语句行，原样保留)。类型实测出现：`line` / `toggle` / `branch` / `expr` / `user` / `covergroup`（`fsm_state` / `fsm_arc` 无点时 summary 仍列出）。
- 归一化：`f` 若在 repo root 下则转成相对 POSIX 路径，否则原样保留；point key = 归一化后的字段元组（不含 count）。
- 合并：同 key 计数求和，并记录命中来源 run（`sources`），用于缺口归因。
- 产出 `merged.dat`：**全量**同格式回写（相对路径），保留 UVM / tb / design 全部点，供 `verilator_coverage --report/--annotate/--write-info` 与后续工具直接消费（实测 annotate 能按 cwd 解析相对 `f`）。
- 产出 `scoped.dat`：同一模型按 `coverage/<dut>.yaml` 的 `scope` / `exclude` 过滤后的子集；dv 的统计、阈值判定与 `--annotate` 都以它为准，保证"签核口径"可复现，同时它本身也能被工具单独打开。

### 2.5 testplan 关联与缺口（`src/dvstack/coverage/plan.py`）

| 数据侧 | 归一化 | 与 testplan 对账 |
|---|---|---|
| `t=covergroup`，`h=<cg>.<cp>.<bin>` | 去掉 `__vlAnonCG_` 前缀（class 内 covergroup） | 匹配 `cg_<dut>_tp<nn>_<mm>`（+ 可选 `.<cp>`） |
| `t=user`，`h=<inst>.<label>` / `o=<label>` | 取 label | label 需符合 `cg_<dut>_tp<nn>_<mm>` 才关联，否则计入"未登记" |

三类结论：

1. **命中情况**：每个 testplan coverage 条目的 bins hit/total 与未命中 bin 列表（`<cg>.<cp>.<bin>` + `file:line`）。
2. **缺口（阻断）**：testplan 声明了 coverage 但 dat 里没有任何对应点（常见原因：covergroup 被 COVERIGN 忽略、没跑对应 case、scope 被 exclude）。
3. **未登记（warn）**：dat 里有 functional 点但不在任何 testpoint 的 `coverage:` 里。

### 2.6 `dv coverage` 命令与产物

```
dv coverage [--dut D] [--config C] [--run-id ID | --dat FILE ...] [--all-configs]
            [--annotate] [--list]
```

- 数据源：默认取最近一次带 coverage 的 `dv regress` run（读 `regress/results/<id>/summary.json` 的 `results[].coverage`）；`--run-id` 指定；`--dat` 显式给文件（可多次，用于 `dv run --cov` 的单 run 或外部 dat）；`--list` 只打印将要合并的源。
- `--config` 缺省时：只有一个 config 就用它；多个 config 且未加 `--all-configs` → 报错并列出可选 config（与 `resolve_config` 的行为一致，不猜）。
- scope 过滤后统计；阈值判定；写 `coverage/results/<run_id>/` 与 `history.jsonl`。
- 产物：`merged.dat` / `scoped.dat` 总是产出（纯 Python，不依赖外部工具）；`coverage.info`（lcov）默认产出、`annotate/` 需 `--annotate`，两者都调 `verilator_coverage`（`toolchain.yaml` 的 `coverage` 组，缺失时 warn 并跳过，不影响阈值判定）。
- 退出码：阈值全部达标且无缺口 → 0；否则 1。

### 2.7 报告字段

`report.md`：

```
产物：merged.dat（全量，工具原生） / scoped.dat（签核口径） / coverage.info（lcov） / annotate/（可选）
概览：scope / 数据来源（run: test@config#seed kind） / 合并点数 / 阈值配置来源
code coverage：type | covered | total | pct | threshold | verdict
functional coverage：testpoint | coverage 条目 | bins hit/total | pct | 未命中 bin（file:line）
缺口：testplan 声明但无数据（阻断项）
未登记：dat 中存在但未登记的 functional 点（warn）
未覆盖 code 点：按文件聚合（文件 | 未覆盖点数 | 行号样例）
annotate：目录说明（仅 --annotate）
```

`summary.json`（对齐 S7 形状）：

```
run_id / dvstack_version / started_at / dut / config(s) / scope / exclude
sources: [{run_id, test, config, seed, kind, dat}]
code: {line: {hit, total, pct, threshold, ok}, ...}
functional: [{tp, coverage, hit, total, pct, uncovered: [...]}]
gaps: [...]  unregistered: [...]  coverign: [...]
verdict: pass | fail
```

### 2.8 工具原生 DB 与后端契约

dv **不做覆盖率格式转换**：采集与合并都走后端工具自己的 DB 形态，dv 只在上面叠三件工具不做的事——scope 口径、阈值判定、testplan 关联与缺口。这样换商业工具时，db merge 与查阅仍由工具完成，dv 只需补 testplan 对应。

| 环节 | Verilator（本轮已验证） | VCS / Verdi（占位，未实现） |
|---|---|---|
| 编译开关 | `--coverage` + 生成的 `dvstack_cov.cpp` | `vcs -cm line+cond+fsm+tgl+branch+assert` |
| per-run DB | `<run_dir>/coverage.dat`（仿真写出，dv 不改写） | `simv -cm_dir <run_dir>/cov_work` → vdb |
| 合并 | dv 按归一化 key 求和 → `merged.dat` / `scoped.dat` | `urg -dir a.vdb b.vdb -dbname merged.vdb` |
| 工具侧报告 | `verilator_coverage --report summary,hier`、`--write-info coverage.info`、`--annotate` | `urg -report`、`verdi -cov -dbname merged.vdb` |
| dv 侧点列表 | 解析 `.dat`（§2.4） | 需后端提供归一化点列表（如解析 `urg` 文本输出），未实现 |

`Backend` 新增的覆盖率接口（Verilator 实现；VCS 抛"未实现"，`dv coverage` 直接报错、不产出空报告）：

- `coverage_build_args(build_dir)` / `coverage_sources(top)` / `coverage_plusarg(path)`：编译期与运行期开关；
- `coverage_db(run_dir)`：per-run 原生 DB 路径；
- `coverage_points(db_paths, root)`：把原生 DB 读成 dv 的归一化点列表（Verilator 解析 dat）；
- `coverage_merge(points, out)`：写回原生 DB（Verilator 由 dv 写 dat；VCS 为 `urg`）。

### 2.9 代码改动清单

```
src/dvstack/coverage/{__init__.py,dat.py,scope.py,plan.py,runner.py,result.py,report.py}   # 新增：解析/合并/scope/关联/阈值/报告（scope.py 为 as-built 新增，见 §7 A1）
src/dvstack/flow/backends/base.py + verilator.py                                  # cov 构建参数、生成源、plusarg；vcs 保持不实现
src/dvstack/flow/build.py                                                        # cov 变体目录、生成 dvstack_cov.cpp、exit_source(cov)、COVERIGN 扫描
src/dvstack/flow/run.py                                                          # simulate() 传 +DV_COV、返回 coverage 路径
src/dvstack/regress/runner.py                                                    # --cov：cov 构建 + 每 job dat + summary 字段
src/dvstack/cli.py                                                               # dv coverage 子命令；build/run/regress 加 --cov
src/dvstack/toolchain.yaml                                                       # coverage 组：verilator_coverage（optional，仅 lcov / annotate 需要）
src/dvstack/templates/project/layout.yaml + coverage_README.md.tmpl              # dv init 渲染 coverage/README.md（不渲染 yaml 内容）
examples/minimal/{tb/demo/env/demo_pkg.sv,coverage/demo.yaml,README.md}
docs/coverage_guide.md                                                           # 新增：收集/合并/关联/阈值/Verilator 限制（COVERIGN、disable iff）
docs/framework_spec.md（§3/§9/§11/§14）、docs/methodology.md（覆盖率门禁）、docs/review_checklist.md
.agent/CONTEXT.md、plan-verification-framework.md
tests/test_coverage.py                                                           # dat 解析/归一化/合并/关联/阈值/写出路径
tests/test_flow_cli.py、tests/test_init.py、tests/test_regress_runner.py           # --cov、dv coverage 后端报错、coverage/README.md
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | dat 解析与合并 | `coverage/dat.py`：解析、字段归一化、point key、求和合并、`merged.dat`（全量）与 `scoped.dat`（签核子集）回写 |
| ② | 收集链路 | cov build 变体、`dvstack_cov.cpp` + `exit_source(cov)`、`--coverage` 编译参数、`+DV_COV`、`simulate()`/`regress` 贯通、COVERIGN 扫描；后端覆盖率接口（Verilator 实现 / VCS 占位报错） |
| ③ | testplan 关联与缺口 | `coverage/plan.py`：covergroup/user 归一化、条目匹配、缺口与未登记判定 |
| ④ | 阈值、报告与产物 | `coverage/<dut>.yaml` 读取、`summary.json` / `report.md` / `history.jsonl`；工具原生产物 `coverage.info`（lcov）与 `--annotate`（基于 `scoped.dat`） |
| ⑤ | CLI 与脚手架 | `dv coverage`（`--run-id` / `--dat` / `--all-configs` / `--annotate` / `--list`）、`--cov` 开关、toolchain coverage 组、`dv init` 的 `coverage/README.md` |
| ⑥ | 示例 | `examples/minimal` covergroup 改写为 `with function sample()`、`coverage/demo.yaml`、README 增补覆盖率命令与结果 |
| ⑦ | 文档与验证 | `docs/coverage_guide.md`、spec / methodology / checklist / CONTEXT / 主计划；单测 + 示例端到端 + 三条退出路径反证 |

---

## 4. 验收（已实施，2026-12-10）

- [x] `dv build` / `dv run` / `dv regress` **不带** `--cov` 时行为与现状一致，既有单测全绿（201 个单测 OK）
- [x] `dv run --cov -t demo_tp01_01_rand_01 --config cfg_example --seed 7`：`regress/results/runs/demo/cfg_example/demo_tp01_01_rand_01_s7/coverage.dat` 存在；repo 根**没有** stray `coverage.dat`
- [x] FAIL 用例 `demo_tp01_02_dir_01`（`$fatal` 路径）同样产出 `coverage.dat`
- [x] `dv regress --cov -l regress/testlists/demo_smoke.yaml`：4 个 job 都产出 dat，`summary.json` 的 `results[]` 带 `coverage` 路径
- [x] `dv coverage`（默认最近一次 regress run）：产出 `merged.dat` + `scoped.dat` + `summary.json` + `report.md`；code 统计只含 design 文件（UVM 源被排除，报告里能看到 design 文件名）
- [x] 工具原生产物可用：`merged.dat` 为**全量**（含 UVM/tb 点），`verilator_coverage --report summary merged.dat`（cwd=repo root）可读且各类型 total 与 dv `summary.json` 的全量点数一致（31046 点 = line 12288 + toggle 328 + branch 16472 + expr 1954 + covergroup 4）；`scoped.dat` 只含 scope 内点，dv 报告的 code 数字来自它（line 3/3、toggle 72/182、branch 2/2、expr 2/2，与 `verilator_coverage --report summary scoped.dat` 逐项一致）；`coverage.info`（lcov）产出；per-run `coverage.dat` 未被 dv 改写（sha256 前后一致）
- [x] functional 关联：报告里 `cg_demo_tp01_01.cp_addr` 2/2、`.cp_rdata_match` 1/2，未命中 bin `cp_rdata_match.mismatch @ tb/demo/env/demo_pkg.sv:134`；改坏 covergroup（重新引入 class 成员引用）→ 出现"声明但无数据"缺口且退出码 1
- [x] 阈值：`coverage/demo.yaml` 阈值调到 100 → 退出码 1、报告标 FAIL；调回可达值 → 0
- [x] 未登记点：加一个不在 testplan 的 `cover` label → 报告"未登记"warn，不阻断（退出码 0）
- [x] `dv coverage --annotate` 产出 `annotate/`（基于 `scoped.dat`，含 `demo_reg_slave.sv` 标注），且 `verilator_coverage --report summary merged.dat`（cwd=repo root）可读
- [x] 后端契约：`project.sim = vcs` 时 `dv coverage` 明确报"该后端未实现覆盖率收敛"，不产出空报告（另有单测覆盖）
- [x] `dv coverage --dat <file>` 对单 run dat 也能出报告；多个 config 且未加 `--all-configs` → 明确报错（单测覆盖）；`--dat` 指向不存在的文件 → `coverage dat 不存在: …`
- [x] 单测：`tests/test_coverage.py` 28 项（dat 解析含 `\x01`/`\x02`、注释行、畸形行、写回保留字段前分隔符、路径归一化、合并求和、`__vlAnonCG_` 去前缀、per_instance 层次前缀、条目匹配、缺口/未登记、阈值判定、scope 分类与设置校验、vcs 未实现、多 config 报错）
- [x] 文档：`docs/coverage_guide.md`、spec §2/§3/§4.1/§9/§11 + 新增 §14、methodology 门禁、review checklist §5、CONTEXT、主计划 S8 标完成、`examples/minimal/README.md`
- [x] `examples/async_fifo_formal/` 保持未跟踪、未修改

---

## 5. 不做（边界）

- UCIS 读写 / 格式转换（Verilator dat ↔ vdb）、跨仿真器 DB 合并；VCS / urg / Verdi / IMC 只留 `toolchain.yaml` 占位与后端契约（§2.8），不写未验证实现
- 改写或裁剪 per-run 原生 DB（`coverage.dat` 原样保留；过滤只体现在 dv 自己产出的 `scoped.dat`）
- 覆盖率驱动的自动用例生成、覆盖率反写 testplan `status`
- waiver / 豁免流程与记录（S12）
- per-instance / per-module 细粒度阈值、`exclude` 之外的高级过滤（如 toggle 位宽裁剪）
- 把覆盖率并入 `dv regress` 的 pass/fail 判定
- formal 与仿真覆盖率统一
- 覆盖率历史趋势图 / 趋势回归

---

## 6. 已实测的 Verilator / verilator_coverage 事实（本轮证据）

环境：`verilator 5.050`、`verilator_coverage 5.050`（`/opt/homebrew/bin`）；**无** `vcs` / `urg` / `verdi`。

| # | 事实 | 证据 |
|---|---|---|
| E1 | `--coverage` 全开，dat 记录为 `C '<fields>' <count>`，字段 `\x01` 分隔、`\x02` 键值分隔 | spike dat：`C '^Af^Bdut.sv^Al^B10^n^B10^t^Bbranch^Apage^Bv_branch/spike_dut^Ao^Bif^BS^B10^Ah^Bspike_tb.u_dut' 8` |
| E2 | 类型实测：`line` / `toggle` / `branch` / `expr` / `user` / `covergroup`；covergroup 另有 `bin` 字段，user 点 `o` = label、`h` = `<inst>.<label>` | spike1 / spike cg |
| E3 | 正常 `$finish` 由 main 写默认 `coverage.dat` 到 **cwd**；`+verilator+coverage+file+<path>` 可改，**但目录不存在时进程 rc=1** | `+verilator+coverage+file+out/custom.dat`（目录已存在）成功；`nodir/custom.dat` → rc=1 |
| E4 | `$fatal` **不执行 final 块**（`FINAL_REACHED` 未打印、无 coverage.dat） | fatal spike：rc=1，`COVERAGE MISSING` |
| E5 | `Verilated::addExitCb` 回调在 `vl_fatal` 里被调用（`runExitCallbacks()` 后 `std::exit(1)`）→ 用它可覆盖 `$fatal` 路径 | `verilated.cpp:194-213`；exit-cb spike 在 `$fatal` 下产出 `out_cb.dat` |
| E6 | `final` + `_exit` 绕过 exit callback 与 main 写出 → 必须在 final 里显式 DPI 写 | exit spike：`final`+`_exit` → `COVERAGE MISSING`；加 `dvstack_write_coverage` 后产出 dat |
| E7 | `VerilatedCov::write(path)` 与 `VerilatedContext::coverageFilename(path)` 可用；helper `.cpp` 必须与 `--coverage` 同进同出（否则链接失败） | 不带 `--coverage` 编译带 helper 的 exit 源 → `make ... exited with 2` |
| E8 | class 内 covergroup **可采集**，但 coverpoint 引用外层 class 成员时整组被忽略 | `%Warning-COVERIGN: cgclass_tb.sv:9:24: Unsupported: 'covergroup' coverpoint referencing enclosing class member; ignoring covergroup '__vlAnonCG_cg_h'`；引用 module 变量或 `with function sample()` 参数则正常出点 |
| E9 | class 内 covergroup 在 dat 里名字为 `__vlAnonCG_<name>`，module 内为 `<name>`；显式 bin 名保留（`low`/`high`），自动 bin 为 `auto_N` | `v_covergroup/__vlAnonCG_cg_a ... bin^Blow^Bh^B__vlAnonCG_cg_a.cp_v.low` |
| E10 | `cover property (@(posedge clk) expr)` 可采集（进 `v_user`，label 可见）；**带 `disable iff` 触发 5.050 内部错误** | `tb.sv:12:61: ../V3Localize.cpp:203: AstVarRef not under function` |
| E11 | `verilator_coverage --write merged.dat a.dat b.dat` 合并 = 同 key 计数相加；`--report summary|hier` 为文本；`--write-info` 产出 lcov；`--annotate <dir>` 能按 **cwd 相对路径** 找到源文件并用 `%` 标记未全覆盖行；`--filter-type` 只能按类型过滤，**不能按文件** | spike：merge 后 summary 分母不变；annotate 成功输出 `dut.sv`/`tb.sv` |
| E12 | `examples/minimal`（UVM）带 `--coverage` 全量构建 44.7s，不带 45.0s（链接因缺 helper 失败，编译阶段同量级）→ coverage 插桩不是编译瓶颈 | 实测两次 verilator 全量构建 |
| E13 | 该构建的 dat 共 31041 点 / 7MB / 146 个文件，绝大多数是 UVM 源；当前 `cg_demo_tp01_01` **零个点**（两个 coverpoint 都引用 class 成员 `last_t`） | `grep cg_demo_tp01_01 coverage.dat` → 0 匹配；类型分布 `branch 16472 / line 12287 / expr 1954 / toggle 328`，无 `user` / `covergroup` |

---

## 7. as-built 偏差（与 §2/§3 计划不同之处）

| # | 计划 | as-built | 原因 |
|---|---|---|---|
| A1 | `coverage/{__init__,dat,plan,runner,result,report}.py` 六个模块 | 另加 `coverage/scope.py` | scope 分类（filelist 展开 + 目录前缀 + 永不计入的 uvm/uvm_lib）与设置校验自成一块，复用 `flow/filelist` 的展开逻辑后仍需独立模块才不把 runner 撑大 |
| A2 | 报告数据来源逐点归因（每个点来自哪个 run） | 只做 run 级 `sources`（哪次 run 的哪些 job / dat） | 合并后同 key 的点无法唯一归因到单个 run；逐点归因需要保留 pre-merge 映射，收益低于复杂度 |
| A3 | `coverage.info` / `annotate/` 基于哪份 dat 未定 | 一律基于 `scoped.dat` | 签核口径与工具侧浏览一致；全量浏览用 `merged.dat` 自行 `--report` |
| A4 | 示例阈值按 §2.2 缺省（line 90 / toggle 80 / branch 80 / expr 70 / functional 100） | `coverage/demo.yaml` 改为 `toggle: 30`、`functional: 75` | demo DUT 是 8×8 寄存器堆、smoke 只写几个地址（toggle 实测 39.56%）；`cp_rdata_match.mismatch` 只有不在 smoke testlist 里的负向用例命中（functional 实测 75%）。示例必须是可达的 PASS，否则示例本身永远 FAIL |
| A5 | `.gitignore` 里 `**/coverage/` | 改为 `**/coverage/results/`（项目模板 `gitignore.tmpl` 同步） | `coverage/<dut>.yaml` 是要提交的用户设置，整目录忽略会让它无法入库 |
| A6 | `tests/test_regress.py`（如存在） | 实际文件是 `tests/test_regress_runner.py`，在其中给 FakeBackend 加 `coverage_db` / `coverage_plusarg` 并加 `--cov` 用例 | 计划里的文件名是猜测 |
| A7 | 组名按 `cg_<dut>_tp<nn>_<mm>` 规范校验 | 不做命名规范校验：不规范的组名不会被 testplan 命中，落进"未登记" | 规范校验会让不规范的 covergroup 被静默丢弃，比 warn 更危险 |
| A8 | 写回 dat 的字段分隔符未明确 | `write_dat` 每个字段前都补 `\x01`（含第一个） | 少了它 `verilator_coverage --annotate` / `--write-info` 找不到源文件行（`--report summary` 却正常，最初表现为空 `annotate/` 与 22 字节 `coverage.info`） |
