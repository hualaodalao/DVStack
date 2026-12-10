# dv coverage 使用指南

`dv coverage` 把各 run 的原生覆盖率 DB 合并成签核口径：scope 过滤 → code 分类统计 → functional 与 testplan `coverage:` 条目对账 → 阈值判定 → 产物。
采集由 `dv build` / `dv run` / `dv regress` 加 `--cov` 完成。

dv 只补工具做不到的那部分：**scope 口径、阈值判定、testplan 关联与缺口**。工具原生产物（`merged.dat` / `scoped.dat` / `coverage.info` / `annotate/`）照常产出，
换商业工具（VCS / Verdi）后 db merge 与查阅由工具自己完成，dv 只需补 testplan 对应。

当前只实现 Verilator 后端；`project.sim = vcs` 时 `dv coverage` 明确报"未实现覆盖率收敛"，不产出空报告。

---

## 1. 环境

| 工具 | toolchain 组 | 校验命令 | 本机验证版本 |
|---|---|---|---|
| verilator | `simulators` | `verilator --version` | 5.050 |
| verilator_coverage | `coverage`（可选） | `verilator_coverage --version` | 5.050 |

dv 自己解析 `.dat`，统计、阈值与 testplan 关联**不依赖** `verilator_coverage`。它只用于工具原生产物：
缺 `verilator_coverage` 时打印 warn 并跳过 `coverage.info` 与 `annotate/`，不影响判定结果。

---

## 2. 五分钟跑通

`examples/minimal` 已具备 design / tb / testplan / regress 全链路：

```bash
cd examples/minimal
dv regress --cov -l regress/testlists/demo_smoke.yaml   # 4 个 job，各写自己的 coverage.dat
dv coverage                                             # 合并最近一次带 coverage 的 regress run
dv coverage --annotate                                  # 另出 annotate/ 源码标注
dv coverage --list                                      # 只列要合并的 dat，不跑
```

终端输出：

```
coverage: demo_cov_20261210_2f0f1a: PASS — line 100.0%, toggle 39.56%, branch 100.0%, expr 100.0%
  gaps 0, unregistered 0
  merged: …/coverage/results/demo_cov_20261210_2f0f1a/merged.dat
  scoped: …/coverage/results/demo_cov_20261210_2f0f1a/scoped.dat
  lcov:   …/coverage/results/demo_cov_20261210_2f0f1a/coverage.info
  summary: …/summary.json
  report:  …/report.md
```

打开 `report.md` 判读：

1. **产物**：本次写了哪些文件、哪些没写（缺 `verilator_coverage` / 没加 `--annotate`）。
2. **数据来源**：合并了哪次 regress run 的哪些 job、每个 job 的 dat 路径。
3. **code coverage（签核口径）**：line / toggle / branch / expr 的 covered / total / pct / threshold / verdict。数字只来自 scope 内的点。
4. **functional coverage（testplan 对账）**：每个登记条目的 bins hit/total 与未命中 bin 的 `file:line`。
5. **缺口（阻断）**：testplan 登记了但 dat 里没有对应点——covergroup 被 COVERIGN 忽略、没跑到、或被 exclude。
6. **构建期 COVERIGN / 未登记 / 未覆盖 code 点**：前两项解释 functional 为什么对不上，第三项给补测方向。

退出码：阈值全部达标且没有缺口为 0，否则 1。

---

## 3. 你要写什么

### 3.1 `coverage/<dut>.yaml`

与 `formal/<dut>.yaml` 同构，三个键，未知键即报错：

```yaml
scope: [design]              # design | tb | components 的非空子集；缺省 [design]
exclude: []                  # 文件路径正则（对 repo 相对路径匹配）
thresholds:
  line: 90                   # 0..100 的数或 null；null = 只统计不判定
  toggle: 30
  branch: 80
  expr: 70
  functional: 75             # 缺省 100
```

文件不存在时按缺省运行：`scope: [design]`、`exclude: []`、code 阈值不判定、functional 阈值 100。
`uvm` 与 `uvm_lib`（框架自带的 UVM 骨架）**永远**不在 scope 内，写进 `scope:` 也不会计入。

### 3.2 testplan 登记

沿用 S2 的 `coverage:` 字段（`dv testplan check` 已校验命名）：

```yaml
testpoints:
  - id: TP-demo-01.01
    coverage: [cg_demo_tp01_01.cp_addr, cg_demo_tp01_01.cp_rdata_match]
```

对账是双向的：

- 登记了但 dat 里没有对应点 → **缺口**，阻断（退出码 1）。
- dat 里有但 testplan 没登记 → **未登记**，只 warn，不阻断。

条目可以只写 covergroup（`cg_demo_tp01_01`），此时该组全部 coverpoint 的 bin 都计入。

### 3.3 covergroup 写法（Verilator 5.050 的限制）

1. class 内的 covergroup 用 `with function sample(...)` 形态，coverpoint **只能引用 sample 参数或 module 级信号**。
   引用外层 class 成员时 5.050 整组忽略，只给 `%Warning-COVERIGN ... ignoring covergroup`，
   表现为"testplan 有登记、dat 里没有数据"——`dv build --cov` 会打印 warn，`dv coverage` 报告把它列进缺口与 COVERIGN 两节。
2. `cover property` 不要带 `disable iff`（5.050 内部错误：`V3Localize.cpp:203: AstVarRef not under function`）。
3. class 内 covergroup 的名字在 dat 里被改写成 `__vlAnonCG_<name>`，dv 归一化时去前缀，所以 testplan 里写原名。
4. 带 label 的 `cover` 语句落成 user 点，用 label 关联（`<label>` 视为组名，bin 名同 label）。
5. `option.per_instance = 1` 时 `h` 会带实例层次前缀，dv 从 `page` 取组名、从 `h` 里组名之后取 coverpoint / bin。

```systemverilog
class demo_coverage extends dvstack_coverage_base #(demo_txn);
  covergroup cg_demo_tp01_01 with function sample(bit [7:0] addr, bit rdata_match);
    option.per_instance = 1;
    cp_addr: coverpoint addr { bins low = {[0:3]}; bins high = {[4:7]}; }
    cp_rdata_match: coverpoint rdata_match { bins match = {1}; bins mismatch = {0}; }
  endgroup
  virtual function void sample(demo_txn t);
    cg_demo_tp01_01.sample(t.addr, t.rdata == t.data);
  endfunction
endclass
```

---

## 4. 命令面

| 命令 | 作用 |
|---|---|
| `dv build --cov` | 编译 coverage 变体（`build/<dut>/<cfg>/cov/`，独立 `files.f` / `obj_dir` / `.build_stamp`） |
| `dv run --cov -t <test>` | 编译变体并跑单条 case，dat 落在该 run 目录 |
| `dv regress --cov [-l <testlist>]` | 每个 job 的 run 目录写 `coverage.dat`，`summary.json` 的 `results[]` 带 `coverage` 字段 |
| `dv coverage` | 合并最近一次带 coverage 的 regress run 并出报告 |
| `dv coverage --run-id <id>` | 指定 regress run |
| `dv coverage --dat <file> [--dat <file>]` | 直接给 dat 文件（可重复），不依赖 regress 结果库 |
| `dv coverage --config <cfg>` | 数据源含多个 config 时选一个 |
| `dv coverage --all-configs` | 跨 config 合并（会 warn：不同 `params` 的点集不同，分母不可比） |
| `dv coverage --annotate` | 另出 `annotate/`（`verilator_coverage --annotate`，基于 `scoped.dat`） |
| `dv coverage --list` | 只列要合并的 dat |

`dv.toml` 写 `[coverage] enabled = true` 等价于给 `build` / `run` / `regress` 都加 `--cov`。
不带 `--cov` 时编译与运行路径与 S6/S7 逐字节一致：普通构建不带 `--coverage`，helper `.cpp` 也不参与编译。

---

## 5. 判定语义

- **code**：对 scope 内的点按 `t` 分类（line / toggle / branch / expr），`count > 0` 记为 covered；阈值为 `null` 时不判定。
- **functional**：命中 bin 数 / 登记条目匹配到的 bin 总数；没有登记条目时不算 functional 失败。
- **缺口**：登记条目在 dat 里匹配不到任何点即缺口，**无条件阻断**（与阈值无关）。
- **未登记**：dat 里有、testplan 没登记的 (covergroup, coverpoint) 只 warn。
- **构建期 COVERIGN**：从 `build/<dut>/<cfg>/cov/build.log` 收集，报告列出，本身不额外阻断（缺口会阻断）。
- **结论**：`verdict = 所有 code 阈值达标 且 functional 达标 且 无缺口`；退出码 0 / 1。
- functional 点取自**全量合并**（只去掉 uvm / uvm_lib），不按 design scope 过滤——covergroup 在 tb 的 UVM class 里，按 scope 过滤会误报缺口。
- waiver 不在本命令范围，属 S12 signoff gate。

---

## 6. 常见报错与处理

| 现象 | 原因与处理 |
|---|---|
| `没有带 coverage 的 regress run；先跑 dv regress --cov，或用 --dat 指定 dat 文件` | 采集没开，或回归结果库里没有带 `coverage` 字段的 job |
| `coverage dat 不存在: <path>` | `--dat` 路径错，或 regress 结果里的 dat 被清理 |
| `数据源含多个 config [...]；用 --config 选一个，或 --all-configs 跨 config 合并` | 不同 config 的 `params` 编译出的点集不同，求和会失真 |
| `<backend> 后端未实现覆盖率收敛；dv coverage 目前只支持 verilator` | `project.sim` 不是 verilator |
| `coverage/<dut>.yaml: 未知键 [...]` / `thresholds.line 必须是 0..100 的数或 null` | 设置文件写错，按报错改 |
| functional 全部是缺口 + 报告里有 COVERIGN | coverpoint 引用了外层 class 成员，按 §3.3 改成 `with function sample(...)` |
| functional 有命中但未命中 bin 很多 | 用例没覆盖到那些 bin，或负向用例不在当前 testlist 里 |

---

## 7. 契约附录

### 7.1 产物路径

```
coverage/<dut>.yaml                                   # 设置（提交）
build/<dut>/<cfg>/cov/{files.f,obj_dir/,.build_stamp,
                      dvstack_cov.cpp,dvstack_wave.sv,dvstack_exit.sv,build.log}
regress/results/.../<test>_s<seed>/coverage.dat       # 每个 run 的原生 DB，dv 只读不改写
coverage/results/<dut>_cov_<YYYYMMDD>_<hash6>/
├── merged.dat        # 全量合并（工具原生，可再合并、可被工具直接读）
├── scoped.dat        # scope/exclude 过滤后的签核子集（dv 统计与 annotate 的输入）
├── coverage.info     # lcov（verilator_coverage --write-info）
├── annotate/         # 可选：源码标注
├── summary.json      # dv 自有：统计 / 阈值 / testplan 关联 / 缺口 / 产物路径
└── report.md         # dv 自有：人读报告
coverage/results/history.jsonl                        # 每次运行追加一行
```

`run_id` 的 hash 取自各 dat 的路径 + mtime + size、scope/exclude 与 dvstack 版本，重复跑同一批数据会得到同一 run_id（同日重复则追加 `_r2`、`_r3`）。

### 7.2 dat 格式与归一化

`.dat` 首行是 `# SystemC::Coverage-3`，其余为点行 `C '<payload>' <count>`；payload 里字段用 `\x01` 分隔、
键值用 `\x02` 分隔，**每个字段前都带分隔符（含第一个）**，键为 `t f l n page o bin S h`。

dv 做的事：

1. 解析成 `(fields, count)`，`f` 归一化为 **repo 相对 POSIX 路径**（绝对路径转相对，仓库外保持原样）。
2. 以归一化后的字段集合为 key 合并，同 key 计数相加。
3. 写回时补回每个字段前的分隔符——少了它 `verilator_coverage` 的 `--annotate` / `--write-info` 找不到源文件行。
4. `verilator_coverage` 一律以 **repo root 为 cwd** 调用，dat 里的相对路径才能解析到源文件。

### 7.3 scope 分类

| 类别 | 判定 |
|---|---|
| `design` | `[[design]]` 的 `filelists/<repo>.dv.f` 展开出的文件（逐文件精确匹配） |
| `components` | `dv.lock` 里组件 filelist 展开出的文件 |
| `uvm` / `uvm_lib` | `dv.lock` 的 `[uvm] path` 与框架自带 UVM 骨架目录；**永不计入** |
| `tb` / `tests` | `tb/`、`tests/` 目录前缀 |
| `other` | 都不匹配；不在任何 scope 里 |

### 7.4 三条退出路径都要落盘

Verilator 5.050 的三条退出路径行为不同：正常 `$finish` 由 main 写 `coverageFilename()`（缺省会落到 cwd 的 `coverage.dat`，污染仓库根）；
`$fatal` 不跑 `final`，只跑 `Verilated::addExitCb` 回调；`final` + DPI `_exit` 绕过一切回调与 main 写出。

dv 的做法（`dvstack_cov.cpp` + cov 变体的 `dvstack_exit.sv`）：

- `initial`：`dvstack_cov_register(+DV_COV 路径)` —— 设 `coverageFilename(path)` 并注册 exit 回调（覆盖 `$fatal` 路径）。
- `final`：在 `_exit` **之前**显式 `dvstack_write_coverage(path)`（覆盖 `final` + `_exit` 路径）。
- 正常 `$finish`：main 按 `coverageFilename()` 写出。

helper `.cpp` 与 `--coverage` 同进同出：无 `--coverage` 时 `VerilatedCov::write` 链接失败。

### 7.5 后端契约

`Backend` 上的覆盖率接口（Verilator 已实现，VCS 抛"未实现"）：

| 成员 | 语义 |
|---|---|
| `coverage_supported` / `require_coverage()` | 后端是否支持；不支持时 `dv build/run/regress --cov` 与 `dv coverage` 直接报错 |
| `coverage_build_args(build_dir)` | cov 变体追加到编译命令的参数 |
| `coverage_sources(top)` | cov 变体额外生成到 build 目录的源文件 |
| `coverage_plusarg(path)` / `coverage_db(run_dir)` | 运行期开关与 per-run 原生 DB 路径 |
| `coverage_points(db_paths, root)` | 原生 DB → dv 的归一化点列表 |
| `coverage_merge(points, out)` | dv 的点列表写回原生 DB 形态 |

将来接 VCS / urg 只补这几个成员，dv 的 scope、阈值、testplan 关联与报告不动。

### 7.6 参考例子

`examples/minimal`：`tb/demo/env/demo_pkg.sv` 的 `demo_coverage`（两个 coverpoint、4 个 bin）、
`coverage/demo.yaml`（scope `[design]` + 可达阈值）、`testplan/demo_testplan.yaml` 的两条 coverage 条目、
`regress/testlists/demo_smoke.yaml`（4 个 job）。
