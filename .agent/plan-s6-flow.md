# S6 Python 构建/运行流程（dv sync / lint / build / run）— 实施计划（as-built）

> 状态：已完成（as-built）｜ 计划：2026-12-02 ｜ 实施：2026-12-09
> 规范：`docs/framework_spec.md` §4–§7、§9；UVM 骨架约束见 `hdl/uvm_lib/README.md`
> 依赖：S1（dv.toml / toolchain / components / design 契约）、S3（uvm_lib、examples/minimal、dv init 脚手架）
> 后续：S3b（RAL）、S3c（协议 VIP 导入）、S7（回归）都在本 story 之上

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | 仿真器后端 | 每个仿真器一个 backend 类（`build_cmd` / `run_cmd` / uvm 来源 / 参数语法），S6 交付 **Verilator（本机验证）+ VCS（只写不验证）** | 抽象成 yaml 驱动的命令模板 | VCS 命令行按标准用法写（`-full64 -sverilog -ntb_opts uvm-1.2 -f … -R`），本机无法跑，**交付时明确标"未验证"**，到有 VCS 的机器上第一件事就是跑 `examples/minimal` |
| T2 | 工具版本校验范围 | **只校验本次命令用到的工具**（build/run 查 `sim`，wave 查波形工具），`--strict` 时版本不符报错 | spec 原文"每条命令启动时校验全部 toolchain" | 每条命令全量校验会因一堆 `TBD`/缺失的商业工具刷屏；`role: signoff` 缺失只在 `sim = vcs` 时阻断。落地后改 spec §4.1 |
| T3 | 合并 filelist | `dv build` 生成 **绝对路径** `build/<dut>/<cfg>/files.f`，顺序固定：uvm_pkg → uvm_lib.f → components → design.f → `<dut>_tb.f` → tests | 让用户手写总 filelist | Verilator `-f` 相对路径按 cwd 解析（S3 实测），两份相对 filelist 无法同时用；所有相对路径按各自 filelist 所在目录改写为绝对路径 |
| T4 | design 仓库本地目录 | dv.toml `[[design]]` 增加 **可选 `path`**（本地目录，含 `filelists/<name>.dv.f`），与 `url`/`ref` 二选一；`path` 不 clone、不记 commit，进 dv.lock 标 `local = true` | 只支持 git url | examples/minimal 与单仓库场景需要；有网/无网都能跑通 |
| T5 | verilator/uvm 获取 | `sim = verilator` 时 **`dv sync` 拉取** 到 user repo `.tools/verilator-uvm/`（固定 commit 的 tarball，经 codeload；存在 `src/uvm_pkg.sv` 则跳过），版本写进 toolchain.yaml 与 dv.lock | 要求用户手工准备 / pip 包内置 UVM 源码 | UVM 源码是 Apache-2.0，但 ~361 个文件随 wheel 分发太重；固定 commit 保证可复现 |
| T6 | 增量编译 | Verilator 产物在 `build/<dut>/<cfg>/obj_dir`；`files.f` 内容不变且二进制比所有源文件新则跳过 compile | 每次全编 | 全量 ~38s；config 切换天然分目录 |
| T7 | 单次运行产物目录 | `regress/results/runs/<dut>/<cfg>/<test>_s<seed>/{sim.log, result.yaml, trace.fst}`；`dv run` 与 S7 共用同一个 `run_dir()` 规划函数 | `build/` 下放运行产物 | results 是"结果"不是"构建产物"；S7 的 `<dut>_<tier>_<date>_<hash>/` 在其下再分层，不在 S6 定 |
| T8 | 超时与判定 | `dv run --timeout`（默认 600s）由 dv 管超时；退出码非 0、或日志里没有 `DV_RESULT` 行 → FAIL；结果行与 result.yaml 都写 | 只看退出码 | `$fatal(1)` 已保证 FAIL 退出码非 0；超时/挂死只能靠外层 |
| T9 | `dv lint` 范围 | 正则级结构检查，6 条规则（§2.4），ERROR 时 `dv build` 拒绝；不做语法分析 | 接 verilator --lint-only 做 | 语法错误编译阶段自然暴露；lint 只管"是否遵守骨架约束" |

---

## 1. 目标

1. `examples/minimal` 用 dv 命令端到端跑通：`dv sync → dv lint → dv build → dv run`，Verilator 输出 `DV_RESULT` 行，PASS/FAIL 与退出码一致。
2. `dv init` 新仓库（S3 脚手架）零手工步骤可编译可运行（RTL 位置留空时给出明确提示）。
3. flow 对用户只暴露 dv.toml / tb config yaml / testplan，不写 filelist、不写 plusarg。

---

## 2. 设计

### 2.1 命令面

| 命令 | 行为 |
|---|---|
| `dv sync` | ① `sim=verilator` 时拉取 verilator/uvm 到 `.tools/verilator-uvm/`；② 按 `[components].load` 拉 kind=lib 组件到 `.dv/components/<name>/`，校验 sha256；③ 按 `[[design]]` 解析仓库：`url` 形式 clone/checkout 到 `.dv/designs/<repo>/`，`path` 形式不拷贝；递归读各仓库 `deps.yaml`，同一仓库不同 ref 报错；④ 写 `dv.lock` |
| `dv lint` | 结构检查（§2.4）；ERROR → 退出码 1 |
| `dv lint filelist` | 对 dv.lock 中每个 design 仓库检查 `filelists/<repo>.dv.f` 三条契约；收集 `+define+` 供 build 冲突检查 |
| `dv build [--dut] [--config]` | 校验 toolchain → `dv lint` → 生成 `build/<dut>/<cfg>/files.f` → 调 backend 编译 → 写 `build/<dut>/<cfg>/build.log` |
| `dv run -t <test> [--dut --config --seed --wave --timeout --build-only]` | 未编译先 build → backend 运行 → 解析 `DV_RESULT` → 打印结果行 → 退出码 = PASS ? 0 : 1 |
| `dv wave [--dut --config -t --seed]` | 用 toolchain `waveform` 打开最近一次 run 的 `trace.fst`（verilator→surfer；vcs→verdi `fsdb`） |

缺省值：`--dut` 省略且 `duts` 只有一个 → 用它，否则必须指定；`--config` 省略 → `tb/<dut>/configs/` 只有一个 yaml 用它，没有 yaml 用 `default`（无 defines/params/plusargs），多个必须指定；`--seed` 默认 1。

`dv run` 的 config 选择：S6 只认 `--config`/缺省规则；"按 testplan 的 `configs:` 自动选"归 S7 回归展开。

### 2.2 合并 filelist 顺序（`build/<dut>/<cfg>/files.f`，全部绝对路径）

```
# 1 UVM：verilator 用 verilator/uvm（uvm_pkg.sv）；vcs 用 -ntb_opts uvm-1.2，不写这一行
# 2 uvm_lib.f：相对 hdl/uvm_lib/ 改写为绝对路径（package data）
# 3 components：kind=vip 取 package 内 filelist；kind=lib 取 .dv/components/<name>/<filelist>；相对路径按组件根目录改写
# 4 design.f：按依赖拓扑序（被依赖者在前）取各仓库 filelists/<repo>.dv.f，相对仓库根改写
# 5 tb/<dut>/<dut>_tb.f：相对 tb/<dut>/ 改写
# 6 tests/<dut>/{directed,random,c}/**/*.sv（formal/ 不进仿真 filelist）
```

编译期参数（tb config）：`defines` → `-D<NAME>=<VAL>`；`params` → verilator `-G<NAME>=<VAL>` / vcs `-pvalue+<NAME>=<VAL>`。`defines` 与 design filelist 的 `+define+` 同名不同值 → `dv build` 报错，同名同值放行。

运行期参数：`+UVM_TESTNAME=<test> +UVM_SEED=<seed> +DV_TEST=<test> +DV_CFG=<cfg> +DV_SEED=<seed> +DV_PA_<K>=<v>`（tb config `plusargs`）`+DV_RESULT_FILE=<run_dir>/result.yaml`；tb config 可选 `clk_ns` / `rst_ns` → `+DV_CLK_NS` / `+DV_RST_NS`。

顶层模块固定 `<dut>_top`。

### 2.3 tb config schema（spec §7 补两项可选）

```yaml
name: cfg_example
defines:  { WIDTH: 32 }        # 编译期 -D
params:   { DATA_W: 64 }      # 编译期 -G / -pvalue+
plusargs: { N_WRITES: 6 }      # 运行期 +DV_PA_N_WRITES=6
clk_ns:   10                  # 可选 → +DV_CLK_NS
rst_ns:   100                 # 可选 → +DV_RST_NS
```

### 2.4 `dv lint` 规则（扫 `tb/<dut>/**/*.sv` 与 `tests/<dut>/**/*.sv`，正则）

| # | 规则 | 级别 |
|---|---|---|
| 1 | `tests/<dut>/{directed,random,c}/` 每个文件恰好定义一个类、类名 = 文件名、`extends dvstack_base_test` | ERROR |
| 2 | 用户文件不覆盖 phase 方法：`function/task … (build|connect|end_of_elaboration|start_of_simulation|run|extract|check|report|final)_phase (` | ERROR |
| 3 | `run_test(` 只允许出现在 `tb/<dut>/top/*_top.sv`；`$finish` 在用户文件中出现 | ERROR |
| 4 | 不写字面量 plusarg：`$value$plusargs` / `$test$plusargs` | ERROR |
| 5 | config_db scope 不含通配：`uvm_config_db … ::(set|get)( … "…*…"` | ERROR |
| 6 | `tests/<dut>/**/*.sv` 引用了 dv.toml `duts` 之外的 `<name>_pkg`（import） | WARN |

`dv lint filelist`（design 契约三条）：路径相对、无绝对路径/`..`、文件存在；无 `-f`、无 `-pvalue`/`-parameters`/`-G`；只允许 `+define+ -define +incdir+ -v -y` 与文件路径。

### 2.5 目录与模块

```
src/dvstack/flow/
├── config.py        # 读 dv.toml / tb config yaml / dv.lock；缺省 dut/cfg 规则
├── toolchain.py     # 按"本次用到的工具"校验版本（check 命令取第一行，version "TBD" 跳过）
├── sync.py          # uvm 拉取、组件拉取、design clone/path、deps 递归与冲突、写 dv.lock
├── filelist.py      # 合并 filelist 生成；相对路径→绝对；define 冲突检查
├── lint.py          # dv lint / dv lint filelist
├── build.py         # files.f → backend.build()；增量判断
├── run.py           # run_dir 规划、plusargs 拼装、超时、DV_RESULT 解析、退出码
└── backends/{base,verilator,vcs}.py
tests/test_flow_*.py # 不依赖仿真器的单测；verilator 可用时跑 e2e（否则 skip）
examples/minimal/    # 改为 dv 流程：加 design/ + filelists/demo.dv.f、tb/demo/demo_tb.f，删 run_verilator.sh
```

Verilator backend 常量：build `verilator --binary -j <n> -Wno-fatal -Wno-lint -Wno-width --trace-fst --top-module <dut>_top --Mdir build/<dut>/<cfg>/obj_dir -f files.f`；run = 直接执行 `obj_dir/V<dut>_top`，`--wave` 时加 `--trace`。`+define+UVM_NO_DPI` 由 backend 固定加在 files.f 第 1 行。

### 2.6 examples/minimal 调整

```
examples/minimal/
├── design/                      # 本地"design 仓库"：rtl/ + filelists/demo.dv.f（走 lint filelist 契约）
├── dv.toml                      # 加 [[design]] name="demo" path="design"
├── tb/demo/demo_tb.f            # 与 dv init 脚手架同格式
└── …（其余不变）
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | `flow/config.py` + `toolchain.py` | dv.toml/tb config/dv.lock 读取；缺省规则；按需校验 toolchain；toolchain.yaml 加 verilator 的 `uvm` 条目（commit + tarball url） |
| ② | `flow/sync.py` | uvm 拉取；lib 组件拉取 + sha256；design url/path + deps 递归冲突检测；写 dv.lock |
| ③ | `flow/lint.py` | `dv lint`（6 条）+ `dv lint filelist`（3 条） |
| ④ | `flow/filelist.py` + `backends/*` + `build.py` | 合并 filelist、define 冲突、Verilator/VCS backend、增量编译 |
| ⑤ | `flow/run.py` | `dv run`、`dv wave`；run_dir 规划；DV_RESULT 解析 |
| ⑥ | examples/minimal 切到 dv 流程 | design/ + demo_tb.f + dv.toml；删 run_verilator.sh；README 更新 |
| ⑦ | 验证 + 文档 | 单测；examples/minimal 三条用例经 dv 跑通；`dv init` 新仓库端到端；spec §4.1/§5.1/§7/§9/§11 as-built；主计划 S6 标完成 |

---

## 4. 验收

- [x] `examples/minimal`：`dv sync`（拉 uvm + 本地 design 进 dv.lock）→ `dv lint` OK → `dv lint filelist` OK → `dv build` 成功
- [x] `dv run -t demo_tp01_01_dir_01` → `DV_RESULT … STATUS=PASS`，退出码 0；`demo_tp01_02_dir_01` → FAIL，退出码 1；`demo_tp01_01_rand_01 --seed 7` PASS 且 `N_WRITES=6` 生效
- [x] 产物落 `regress/results/runs/demo/cfg_example/<test>_s<seed>/{sim.log,result.yaml}`；`--wave` 产出波形（`trace.vcd`，见 §6 修正 1）
- [x] 增量：源文件未变时第二次 `dv build` 跳过编译；改 tb 后重编
- [x] `dv init` 新仓库：`dv sync/build/run` 在脚手架上输出 PASS（`[[design]]` 指向本地空 design）
- [x] lint 负向：覆盖 phase / 写字面量 plusarg / config_db 通配 / test 不继承基类 / filelist 含 `-f` 或绝对路径 各被抓到并阻断 build
- [x] define 冲突：design `+define+SIM=1` 与 tb config `SIM: 2` → `dv build` 报错；同值放行
- [x] VCS backend：命令生成有单测覆盖（build/run 命令串），**真机行为未验证**，spec §9 标清
- [x] 单测全部通过（75 项）；spec/主计划/CONTEXT 更新

---

## 6. 实施中修正的结论

1. **波形格式**：Verilator 5.050 没有运行期 `--trace`/`--trace-file` 参数，且本机缺 lz4 头导致 `--trace-fst` 编译失败。改为 `dv build` 生成 `dvstack_wave.sv`（`bind <dut>_top`，`$value$plusargs("DV_WAVE=%s")` 命中才 `$dumpfile`+`$dumpvars`），编译固定 `--trace`，Verilator 落 **VCD**；VCS 用同一 plusarg 落 fsdb（未验证）。
2. **增量判定**：原计划"二进制比所有源文件新"会被 `dv build` 自己生成的 `dvstack_wave.sv` 反复打破。改为 `.build_stamp`（files.f 内容 + 各源文件 mtime/size 的 sha256），构建成功后写入；源文件集合除 filelist 列出的文件外，还包含 `+incdir+`/`-y` 目录下的 HDL 文件，否则 `` `include `` 进来的文件改动不会触发重编。
3. **lint 规则 1**：`tests/<dut>/<kind>/` 路径判定原先取错层级导致规则从不触发，已按相对 root 的 parts 判定；同时允许 test 继承另一个 test（变体 case），继承链须落到 `dvstack_base_test`。
4. **lint 规则 6**：`uvm_pkg` / `dvstack_pkg` 不再计入"引用了 duts 之外的包"的 WARN。
5. **脚手架 tb config**：`dv init` 生成的 `cfg_example.yaml` 原带 `defines`/`params`，而脚手架顶层无对应参数，`dv build` 传 `-G` 后报错；模板改为 defines/params 留空、只留 plusargs 示例。
6. **`[[design]]` 占位**：`url`/`ref` 为 `TBD` 时直接给出"填 dv.toml 或用 path"的提示，不再落到 git clone 报错。
7. **lint 与骨架一致性**：为满足规则 2（不覆盖 phase），driver/monitor 基类新增 `build_extra()` hook，示例与 README/spec 同步。
8. **Verilator 退出阶段 SIGABRT（rc=-6）**：ASAN 定位为上游 5.050 bug——`VlProcess::t_currentp` 会指向已析构进程，新 `VlProcess` 构造时 `VlRNG()` 默认构造读写其 `m_rng`（heap-use-after-free，读+写），与波形无关，带不带 `--wave` 每次都发生；堆被破坏后进程析构阶段偶发 abort（实测 ~40%）。处置：`dv build` 为 Verilator 后端额外生成 `dvstack_exit.sv`（bind 到 top 的 `final` 块），`report_phase` 把判定写入 `dvstack_metrics::exit_status`，`final` 块在主循环结束、最后一拍波形落盘后 `$dumpflush`/`$fflush` 并 DPI `_exit(status)`，跳过 C++ 析构；`exit_status` 为 -1（没跑到 report_phase）时不介入。验证：30 次 `--wave` 全部 rc=0，VCD 与正常析构产物逐字节一致（8923B，末拍 `#320`）；FAIL 路径仍走 `$fatal(1)` → rc=1。VCS 后端 `exit_source()` 返回空串。

---

## 5. 不做（边界）

- 回归调度、seed sweep、triage（S7）；覆盖率合并（S8）；formal（S9）
- design 仓库的 clone 鉴权/镜像配置（沿用本机 git 配置）；依赖递归深度限制为报错不兜底
- `dv run` 按 testplan 自动选 config / 多 config 展开（S7）
- xrun backend（toolchain 已留位，有需要再加一个类）
