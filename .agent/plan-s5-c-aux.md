# S5 C/SystemC 辅助 case 集成 — 实施计划（as-built）

> 状态：as-built｜计划：2026-12-10｜实施：2026-12-10
> 手册：`docs/c_case_guide.md`；规范：`docs/framework_spec.md` §16
> 依赖：S3（uvm_lib hook 骨架）、S6（build/run 与后端契约）——均已完成
> 后续：S10（参考 subsystem 需要 C case 样例）、S11（SoC 自检查 C 双轨）
> 边界：本机无 VCS / SystemC；C 编译交给仿真器自带的系统编译器，不新增 toolchain 组
> 现状事实见 §6，风险与 spike 见 §7，as-built 偏差见 §9

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | 职责边界 | framework 提供：C 平台 API 头 + 仿真侧 glue + 生成的 DPI 导出模块 + 编译挂接 + lint 规则；用户只写 (a) 仿真器无关的 C 源码（golden / selftest），(b) `dvstack_c_bridge_base` 子类（hook 驱动自己的接口） | dv 生成整套 C harness；或让用户自己在 tb 里写 DPI export | 与 S3 hook-only、S4 wrapper、S6 生成 bind 模块同构；C 源码不含仿真器头，才能复用到 FPGA/硅后 |
| T2 | C 源码范围与挂接方式 | `dv build` 编译 `c_cases/<dut>/**/*.c` 全部源（build 是 per (dut,cfg)，回归一次编译跑多个 test，不能按 case 选源）；include 目录 = `c_cases/<dut>/common` + 每个 `selftest/<case>/` + 包内 `hdl/c`；`.c`/`.h` 都进 stamp；**C 源走命令行参数，不进 `files.f`** | 写进 `files.f`；按 case 编译 | coverage 变体已验证"命令行给 `.cpp` + `-CFLAGS`"可行（`coverage_build_args`）；写进 `files.f` 有被当 HDL 解析的风险；按 case 编译与 regress 预 build 冲突 |
| T3 | DPI 导出放哪 | dv 生成 `dvstack_c_export.sv`（bind 到 `<dut>_top`），模块内 `export "DPI-C"` 三个符号，转发到 `dvstack_pkg` 里的静态 bridge 句柄；C 侧只 include 包内 `dvstack_c_plat.h`（自己声明原型，不 include Verilator 生成头） | 用户 tb 写 export；framework 提供接口类型参数化模块 | 与 `dvstack_wave.sv` / `dvstack_exit.sv` 同构；用户 tb 不出现 export 声明；C 侧不依赖仿真器头。**风险见 R1**（Verilator 对"模块内 export 且消耗时间的 task"的支持未验证，先 spike） |
| T4 | 自检查 C 的回报通道 | 框架侧状态寄存器 `dvstack_metrics::c_status`（-1 未回报 / RUNNING / PASS / FAIL），C 侧 `dv_status(int)`；`dvstack_base_test::report_phase` 把它折进 PASS/FAIL：`c_status == FAIL` → FAIL；case 名 kind 为 `c` 且未回报 PASS → FAIL；`DV_RESULT` 行格式不变，另起 `uvm_info` 行并在 `result.yaml` 加 `c_status:` | 要求 DUT 有真实状态寄存器；或让每个 c case 自己判 | 示例 DUT 无 CSR，改 DUT 会动 S4/S8 已验证的数字；"跑完没报错就算过"违反自检要求；`DV_RESULT` 行是 S7/S12 契约，不能改格式。S11 的映射（平台层改写真实 CSR 地址）写进文档 |
| T5 | C golden 怎么挂 scoreboard | golden 是普通 C 函数，由用户 scoreboard 在 `compare()` 里 `import "DPI-C"` 调用；framework 只规定目录与"不得 include 仿真器头"，不规定函数签名 | framework 定固定签名 / 提供 `dvstack_c_golden_base` | golden 的接口必然跟 DUT 语义绑定，framework 定签名只会逼用户再包一层；示例里 golden 维护影子寄存器，`compare()` 用它核对读回值 |
| T6 | C case 与 agent 的关系 | `c` case 在 `set_config()` 里把 agent 设 passive；`dvstack_c_bridge_base` 子类驱动总线并把期望事务写进 `sb.exp_imp`（与 driver 同构），monitor 照常观测 → "C 驱动激励 + 被动 UVM monitor + scoreboard" 双轨 | bridge 只驱动、期望全靠 golden（要改 scoreboard 基类语义） | 双轨正是 S11 SoC 模板要的样子；不改 `dvstack_scoreboard_base` 的 exp/act 语义 |
| T7 | lint 规则（ERROR 阻断 build） | ① `c_cases/` 下不得 include 仿真器头（`verilated*.h`/`svdpi.h`/`vpi.h`/`uvm_dpi.svh`）；② 不得定义 `main`；③ `selftest/<case>/` 目录名匹配 case 命名、`tests/<dut>/c/<case>.sv` 存在、`<case>.c` 定义入口 `int <case>_main(`、对应 `.sv` import 该符号；④ `import "DPI-C"` 只允许出现在 `tb/<dut>/**` 与 `tests/<dut>/c/**` | 不加 lint | 可移植性与入口符号契约是机制能工作的前提；错配现在会在链接期或运行期才炸，静默到那时成本高 |
| T8 | 示例落在哪 | 改 `examples/minimal`：加 golden + 一个自检查 C case（新 testpoint `TP-demo-01.05`，`method: [c]`），并加进 smoke testlist；**因此必须重跑** `dv regress --cov` → `dv coverage` → `dv gate`，按结果更新 `signoff/demo.yaml` 与 `coverage/demo.yaml`，并记录前后数字差异 | 新建 `examples/c_minimal/` | minimal 已有三份产物，是最小可验证载体；新建仓库要重复 S6–S12 的验证成本。风险是动已验证数字 → 用"重跑 + sha256 核对 + 差异记录"控制 |
| T9 | SystemC/TLM | 只写说明（`docs/c_case_guide.md` 一节 + spec 一句），不实现、不引入依赖 | 引入 SystemC 桥 | 主计划技术要点已定"SystemC 仅性能建模、不做签核"；本机无 SystemC 工具链 |
| T10 | 产物与文档 | 新增 `docs/c_case_guide.md`；spec 新增 §16 + 更新 §2/§3/§9/§11；`docs/methodology.md`（C golden / 自检查 C 标 as-built）；`docs/testcase_guide.md` §3 细化；`docs/review_checklist.md` 加一节 C case review；`.agent/CONTEXT.md`、主计划 S5 行、本计划转 as-built | 只改 spec | 与 S8/S9/S12 一致：每个流程 story 都有一份手册 + spec 一节 |
| T11 | `dv init` | 渲染 `c_cases/<dut>/README.md`（目录与入口符号契约）；`layout.yaml` 的 `files` 加一条；`c_test.sv.tmpl` 从 TODO 骨架改成真骨架 | 不动 | 目录已存在但没有说明，用户无从知道入口符号约定 |
| T12 | 工具链 | 不新增 toolchain 组、不校验 C 编译器版本；C 编译失败按 build 失败处理（沿用 `build.log` 尾部报错） | 加 `c_compiler` 组 | Verilator/VCS 自己调系统编译器；多一个组就多一处"缺失即报错"的假阻断 |
| T13 | 增量 | C 源与头文件显式枚举进 `files`（stamp）；改 C 代码必须触发重编 | 沿用现有 HDL 后缀集合 | `_tracked_files` 只认 HDL 后缀，C 头文件改动现在不会触发重编 |

---

## 1. 目标

1. C golden model 经 DPI-C 挂进 scoreboard，仿真里参与比对。
2. 一个自检查 C 测试能跑通，并经框架状态寄存器回报 PASS/FAIL，结论进 `DV_RESULT` 与 `result.yaml`。
3. C 源码不含仿真器头，机制上可复用到 FPGA/硅后（平台层可替换）。
4. `dv lint` 能挡住不可移植写法与入口符号错配。
5. `examples/minimal` 端到端验证，且 `dv regress` / `dv coverage` / `dv gate` 重跑后结论仍可解释。

---

## 2. 设计

### 2.1 真源与目录

```
user repo
├── c_cases/<dut>/
│   ├── common/                     # 公共头（用户自写，可空）
│   ├── golden/*.c                  # C golden model（无仿真器依赖）
│   └── selftest/<case>/<case>.c    # 自检查 C 测试；入口 int <case>_main(void)
├── tests/<dut>/c/<case>.sv         # UVM 侧 case：import "DPI-C" function int <case>_main()
└── tb/<dut>/env/<dut>_pkg.sv       # scoreboard import golden；env 建 <dut>_c_bridge 并注册

framework（src/dvstack）
├── hdl/c/dvstack_c_plat.h          # C 平台 API（唯一契约，仿真器无关）
├── hdl/c/dvstack_c_plat.c          # 仿真侧实现：转发到 SV 导出符号
├── hdl/uvm_lib/c/dvstack_c_bridge_base.sv   # bridge 基类（hook + 静态句柄）
└── build 时生成 build/<dut>/<cfg>/dvstack_c_export.sv（bind 到 <dut>_top）
```

`c_cases/<dut>/` 不存在时：不生成导出模块、不编译任何 C、`files.f` 与现在逐字节一致（现有示例行为不变）。

### 2.2 C 平台 API（`hdl/c/dvstack_c_plat.h`）

```c
#define DV_STATUS_RUNNING 0
#define DV_STATUS_PASS    1
#define DV_STATUS_FAIL    2

void         dv_write32(unsigned int addr, unsigned int data);
unsigned int dv_read32 (unsigned int addr);
void         dv_status  (int status);
```

- 全部声明放在 `extern "C"` 保护内（Verilator 可能用 C++ 编译器编 `.c`，见 R2）。
- 仿真侧实现 `dvstack_c_plat.c` 转发到 SV 导出符号 `dvstack_c_write32` / `dvstack_c_read32` / `dvstack_c_status`。
- FPGA/硅后：用户用自己的 `dvstack_c_plat.c`（MMIO + 真实状态寄存器地址）替换，**C 测试源码不动**。

### 2.3 DPI 导出与 bridge

生成的 `dvstack_c_export.sv`（bind 到 `<dut>_top`，与 wave/exit 同构）：

```systemverilog
module dvstack_c_export;
  import dvstack_pkg::*;
  export "DPI-C" task    dvstack_c_write32(input int unsigned addr, input int unsigned data);
  export "DPI-C" task    dvstack_c_read32 (input int unsigned addr, output int unsigned data);
  export "DPI-C" function void dvstack_c_status(input int status);
  // task 体：句柄为空 → 记 mismatch 并 $display；否则转发到 dvstack_c_bridge_base::handle
  // function 体：dvstack_metrics::set_c_status(status)
endmodule
bind <top> dvstack_c_export u_dvstack_c_export();
```

`dvstack_c_bridge_base`（uvm_lib）：静态句柄 `handle` + 用户 hook `c_write32(addr, data)` / `c_read32(addr, output data)`；句柄由 env/test 显式赋值（沿用 S3"显式句柄传递"约定，不走 config_db）。

### 2.4 状态寄存器与判定

- `dvstack_metrics` 加 `static int c_status = -1` 与 `set_c_status(int)`。
- `dvstack_base_test::report_phase`：`c_status == FAIL` → FAIL；case 名 kind 为 `c`（按 `<dut>_tp<nn>_<mm>_<kind>_<idx>` 取倒数第二段）且 `c_status != PASS` → FAIL（"C case 未回报状态"）；另起 `uvm_info` 行打印 `c_status`，`result.yaml` 加 `c_status:`；`DV_RESULT` 行格式不变。
- 现有示例 `c_status` 恒为 -1 且 case 名不是 `c` kind → 行为不变。

### 2.5 编译挂接与后端契约

- `flow/filelist.py` 新增 `c_sources(root, dut) -> (sources, headers, include_dirs)`：
  - sources = `c_cases/<dut>/**/*.c`（排序）+ 包内 `hdl/c/dvstack_c_plat.c`
  - headers = `c_cases/<dut>/**/*.h`
  - include_dirs = `c_cases/<dut>/common`、每个 `c_cases/<dut>/selftest/*/`、包内 `hdl/c`（去重保序）
- `Backend` 新增契约：`c_supported`、`c_build_args(sources, include_dirs)`、`c_export_source(top)`；Verilator 实现为 `[<每个 .c 绝对路径>, "-CFLAGS", "-I... -I..."]`，VCS 同形（**未验证**）。
- `flow/build.py`：存在 `c_cases/<dut>/` 时写 `dvstack_c_export.sv`（进 `lines` 与 `files`）、把 C 源/头加进 `files`（stamp）、`cmd += backend.c_build_args(...)`；cov 变体同样处理。

### 2.6 lint 规则（`dv lint` 新增 `lint_c_cases`，ERROR 阻断 build）

| # | 规则 | 级别 |
|---|---|---|
| C1 | `c_cases/` 下 include 仿真器头（`verilated*.h` / `svdpi.h` / `vpi.h` / `uvm_dpi.svh`） | ERROR |
| C2 | `c_cases/` 下定义 `main(` | ERROR |
| C3 | `selftest/<case>/`：目录名匹配 case 命名、`tests/<dut>/c/<case>.sv` 存在、`<case>.c` 定义 `int <case>_main(`、对应 `.sv` import 该符号 | ERROR |
| C4 | `import "DPI-C"` 只允许在 `tb/<dut>/**` 与 `tests/<dut>/c/**` | ERROR |
| C5 | `golden/` 下的 C 文件没有被 `tb/<dut>/` 里任何 `import "DPI-C"` 引用 | WARN |

### 2.7 产物

- 构建：`build/<dut>/<cfg>/{dvstack_c_export.sv, build.log, files.f, .build_stamp}`（C 源用包内/仓库内绝对路径，不复制）。
- 运行：`regress/results/runs/<dut>/<cfg>/<test>_s<seed>/{sim.log, result.yaml（含 c_status）, trace.vcd}`；`DV_RESULT` 行不变。
- 不新增结果库；不写 `c_cases/` 下的任何产物。

### 2.8 代码改动清单

```
src/dvstack/hdl/c/{dvstack_c_plat.h,dvstack_c_plat.c}          # 新增
src/dvstack/hdl/uvm_lib/c/dvstack_c_bridge_base.sv             # 新增
src/dvstack/hdl/uvm_lib/{uvm_lib.f,dvstack_pkg.sv}             # 挂接
src/dvstack/hdl/uvm_lib/base/{dvstack_metrics.sv,dvstack_base_test.sv}   # c_status 判定（加性）
src/dvstack/flow/filelist.py                                   # c_sources()
src/dvstack/flow/build.py                                      # 挂接 + stamp
src/dvstack/flow/lint.py                                       # lint_c_cases()
src/dvstack/flow/backends/{base.py,verilator.py,vcs.py}        # C 契约
src/dvstack/templates/testcase/c_test.sv.tmpl                  # TODO 骨架 → 真骨架
src/dvstack/templates/project/layout.yaml + _meta/c_cases_README.md.tmpl
examples/minimal/{c_cases/demo/**, tests/demo/c/**, tb/demo/env/demo_pkg.sv,
                  testplan/demo_testplan.yaml, regress/testlists/demo_smoke.yaml,
                  signoff/demo.yaml, coverage/demo.yaml, README.md}
docs/{c_case_guide.md, framework_spec.md, methodology.md, testcase_guide.md, review_checklist.md}
.agent/{CONTEXT.md, plan-s5-c-aux.md}、plan-verification-framework.md
tests/{test_c_cases.py, test_init.py, test_flow_build.py, test_flow_cli.py}
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ⓪ | spike：验证 `.c` 走命令行、`-CFLAGS -I`、`extern "C"`、**模块内 export 消耗时间的 task**、与 `+define+UVM_NO_DPI` 共存、与 exit hook（`final` + `_exit`）共存 | `.agent/spike-verilator-dpi-c.md` + R1 退化方案二选一 |
| ① | C 平台层 | `dvstack_c_plat.h/.c`、`dvstack_c_bridge_base.sv`、`c_status` 与 base_test 判定、uvm_lib 挂接 |
| ② | flow | `c_sources()`、build 挂接与 stamp、backend C 契约（Verilator 实现 / VCS 占位）、`lint_c_cases()` |
| ③ | 脚手架 | `dv init` 渲染 `c_cases/<dut>/README.md`；`c_test.sv.tmpl` 改真骨架 |
| ④ | 示例 | golden + 自检查 C case + bridge + testplan/testlist 登记；重跑 `dv regress --cov` → `dv coverage` → `dv gate`，更新 waiver/阈值并记录前后差异 |
| ⑤ | 文档 | `docs/c_case_guide.md`、spec §16 + 相关节、methodology、testcase_guide、review_checklist、CONTEXT、主计划 |
| ⑥ | 单测 | `tests/test_c_cases.py`（源收集、include 目录、lint C1–C5、backend `c_build_args`、`c_cases` 缺失时 files.f 不变）；`test_init.py` / `test_flow_build.py` / `test_flow_cli.py` 按需补 |
| ⑦ | 验证 | 全量单测 + 示例端到端（见 §4） |

---

## 4. 验收（as-built）

- [x] spike 结论落 `.agent/spike-verilator-dpi-c.md`，R1 判定写清；退化方案若启用，在本计划 §8 as-built 记录 —— R1 成立（带时序的 export task 不支持），采用退化 A（时序在 SV 侧），见 §9 D1
- [x] `examples/minimal`：`dv run -t demo_tp01_05_c_01 --config cfg_example` 输出 `DV_RESULT: ... STATUS=PASS`、退出码 0；`result.yaml` 含 `c_status: 1`（`compared: 2`、`mismatches: 0`）
- [x] C golden 参与 scoreboard：把 golden 期望值改错 → 该 case FAIL、退出码 1；改回后 PASS
- [x] 自检查 C 负向：C 内 `dv_status(DV_STATUS_FAIL)` → `STATUS=FAIL`、退出码 1（`c_status=2`）；C 完全不回报 → FAIL（`c_status=-1`，reason `c case did not report DV_STATUS_PASS`）
- [x] 不带 C 的路径行为不变：现有 dir/rand case、formal、`dv lint`、`dv regress`（除新增 job 外）结论与数字可解释（见 §9 D8 的前后数字）
- [x] `c_cases/demo/` 不存在时（临时移走）dv 不再贡献任何 C 相关内容：`files.f` 无 ctrl/dispatch/`c_cases` 条目、`build.log` 无 `-CFLAGS` 与 C 源；恢复后 `files.f` sha256 与移走前一致（`c6be76e1…`）。**注**：该状态下 `examples/minimal` 自身链接失败，因为 `tb/demo/env/demo_pkg.sv` import 了 golden 函数（用 C golden 的必然结果），见 §9 D7
- [x] 改 C 源码或头文件 → `dv build` 触发重编；不改 → `build: up to date`
- [x] lint C1–C4 各有一条负向用例被 ERROR 阻断；C5 只 warn（另新增 C6 与"c case 必须有 selftest 入口"反向规则，见 §9 D5）
- [x] `dv regress --cov` / `dv coverage` / `dv gate` 重跑后 verdict 与 waiver 变化有记录（`signoff/demo.yaml` / `coverage/demo.yaml` 未改，见 §9 D8）
- [x] 单测全绿（新增 `tests/test_c_cases.py` 20 项，全量 252 项）；`examples/async_fifo_formal/` 保持未跟踪、未修改
- [x] 文档：`docs/c_case_guide.md`、spec §16、methodology、testcase_guide、review_checklist、CONTEXT、主计划 S5 标完成

---

## 5. 不做（边界）

- 不做 SystemC/TLM 桥接（只写说明）
- 不生成 C 代码、不引入 C 侧构建系统（CMake/Makefile）
- 不新增 toolchain 组、不校验 C 编译器版本
- 不做 C 侧覆盖率、不做 C 侧随机
- 不改 `DV_RESULT` 行格式
- 不要求 DUT 提供状态寄存器（框架状态寄存器；S11 再映射到真实 CSR）
- 不规定 golden 的函数签名
- 不按 case 编译 C 源码
- VCS 侧只实现不验证（与 S6/S8 同策略）

---

## 6. 现状事实（本轮核对）

| # | 事实 | 证据 |
|---|---|---|
| F1 | `c_cases/<dut>/{common,golden,selftest}` 与 `tests/<dut>/c/` 已在脚手架；`tests/<dut>/c` 已被 lint / filelist / `dv run` 识别 | `templates/project/layout.yaml`；`flow/lint.py:18`、`flow/filelist.py:9`、`flow/run.py:16` |
| F2 | `templates/testcase/c_test.sv.tmpl` 是 TODO 骨架（"TODO: scoreboard 接 C golden"） | 该文件 30/34 行 |
| F3 | testplan 已支持 `c` kind，并会检查 case 文件存在、登记与 testlist 引用 | `src/dvstack/testplan.py:8-15,74-89,102-114` |
| F4 | Verilator 路径已验证两件事：DPI **import** 可用；C/C++ 源可作为命令行参数参与 `--binary` 构建且 `extern "C"` 符号可被 SV import | `flow/backends/verilator.py:88-122`（import `_exit`）、`:10-28,124-129`（`dvstack_cov.cpp` 走 `coverage_build_args`） |
| F5 | DPI **export**（尤其消耗仿真时间的 task）**未验证**；`+define+UVM_NO_DPI` 只关 UVM 自己的 DPI | `flow/backends/verilator.py:44`；本机无 export 先例 |
| F6 | backend 契约集中在 `flow/backends/base.py`；coverage 变体的做法是"生成的源写进 build 目录、参数走 `coverage_build_args`、源文件只进 `files`（stamp）不进 `files.f`" | `flow/backends/base.py:50-75`；`flow/build.py:88-115` |
| F7 | `_tracked_files` 只认 HDL 后缀 → C 头文件改动现在不触发重编 | `flow/build.py:13,25-38` |
| F8 | PASS/FAIL 只看 UVM 错误数 + `dvstack_metrics::mismatches`；`DV_RESULT` 行被 `flow/run.py:13` 的正则与 S7/S12 依赖 | `hdl/uvm_lib/base/dvstack_base_test.sv:41-72`；`flow/run.py:13-15` |
| F9 | 示例 DUT 无状态寄存器；driver 是唯一总线驱动（2 周期写时序），monitor 在写后一拍采 `rdata` | `examples/minimal/design/rtl/demo_reg_slave.sv`；`tb/demo/env/demo_pkg.sv:50-94` |
| F10 | 示例当前 gate 结论依赖三条 waiver 与 smoke testlist 的 sha256；改 testlist 会让 `dv gate` 报 stale，必须重跑 | `examples/minimal/signoff/demo.yaml`；S12 `checks.py` 的 stale 判定 |
| F11 | `c_cases/` 目前完全不在 lint 范围（`user_files()` 只扫 `tb/<dut>/**/*.sv` 与 `tests/<dut>/**/*.sv`） | `flow/lint.py:25-26` |
| F12 | `regress/runner.py` 不解析 `result.yaml`（按 `DV_RESULT` 行 + rc 判 kind），故 `result.yaml` 加字段是加性的 | `flow/run.py:76-91` |
| F13 | 本机：Verilator 5.050（`--binary` / `--exe` / `-CFLAGS` / `-LDFLAGS` 可用）、Apple clang 17.0.0；无 SystemC、无 VCS | `verilator --help`、`cc --version` |

---

## 7. 风险与 spike

| # | 风险 | 处置 |
|---|---|---|
| R1 | Verilator 不支持"模块内 `export "DPI-C" task` 且消耗仿真时间" | spike 先验。退化 A：export 只做 function（投递请求/取结果），时序由 SV 侧常驻进程驱动；退化 B：export 声明放用户 tb 模块，framework 只提供头与 glue。判定写进 §8 |
| R2 | `.c` 被当 C++ 编译导致符号 mangling，DPI 链接失败 | 头与 glue 的声明全部 `extern "C"` 保护；spike 验证 |
| R3 | `-CFLAGS` 传参形态（Verilator 需整体一个参数）与 include 顺序 | spike 验证；include 顺序固定为 common → selftest 各目录 → 包内 `hdl/c` |
| R4 | 示例改动牵动已验证的 regress / coverage / gate 数字 | 重跑并记录前后差异；`signoff/demo.yaml` / `coverage/demo.yaml` 如需改，逐条写理由；不为了让数字不变而绕开机制 |
| R5 | bridge 静态句柄在并行回归下是否安全 | 回归是进程级并行，每进程一个仿真，无共享；仅记录 |
| R6 | lint C3 的入口符号检查是文本级，可能误判宏包装 | 只匹配"存在 `int <case>_main(`"，误报再放宽；不做语义分析 |

spike 产物：`.agent/spike-verilator-dpi-c.md`（结论 + 采用的退化方案 + 复现命令）。

---

## 8. 待评审确认点（已确认，按建议执行）

1. 状态寄存器放框架侧（`dvstack_metrics::c_status`）而不是要求 DUT 提供 CSR —— **已确认**。
2. `c` case 用 passive agent + bridge 驱动（期望事务由 bridge 写 `sb.exp_imp`）—— **已确认**。
3. 示例改动 `examples/minimal`（会动已验证的 regress/coverage/gate 数字并需重跑）vs 新建 `examples/c_minimal/` —— **改 `examples/minimal`**，已重跑并记录（§9 D8）。
4. R1 退化方案优先级：bridge 时序放 SV 侧（退化 A）优先 —— **已确认并采用**（R1 成立，退化 B 未用）。

---

## 9. as-built 偏差

| # | 计划 | as-built | 原因 |
|---|---|---|---|
| D1 | T3：`dv build` 生成 `dvstack_c_export.sv`，模块内 `export "DPI-C"` 三个符号，转发到 `dvstack_pkg` 里的静态 bridge 句柄 | **不生成 export 模块**。改为：C 测试跑在 pthread 里，平台调用投请求后阻塞；`dv build` 生成 `dvstack_c_ctrl_pkg.sv`（package 级 DPI import + 派生类 + 静态工厂）+ `dvstack_c_ctrl_bind.sv`（注册句柄）+ `dvstack_c_dispatch.c`（入口分发表）；uvm_lib 侧是 `dvstack_c_ctrl_base`（无 DPI）+ `dvstack_c_bridge_base`（每拍 poll，用用户 hook 完成耗时事务） | R1 成立：Verilator 5.050 不支持带时序的 `export "DPI-C" task`（`%Error-UNSUPPORTED`，`-Wno-UNSUPPORTED` 无效）；且 package 级 DPI import 即使不调用也强制链接、class 级 import 是语法错误，uvm_lib 不能持有 import |
| D2 | 句柄是 `dvstack_pkg` 的 package 变量 | class 作用域静态 `dvstack_c_ctrl_base::handle` + `get()` / `set()` | 从未赋值的 package 变量被常量折叠成 `VlNull`，虚调用在 C++ 侧编译不过 |
| D3 | 实现类在模块作用域 `new` | 类内静态工厂 `dvstack_c_ctrl_impl::create()` | 模块作用域 `new()` 静默构造基类，`new pkg::cls()` 直接报错 |
| D4 | `flow/filelist.py` 新增 `c_sources() -> (sources, headers, include_dirs)` | 新模块 `flow/csrc.py`，返回 4 值（多一个 selftest case 列表，供生成 dispatch 表） | 与 filelist 解析职责分开；dispatch 表需要 case 列表 |
| D5 | lint C1–C5 | C1–C6 + 一条反向规则：新增 C6（DPI 可见符号必须带 C linkage）与"`tests/<dut>/c/<case>.sv` 必须有 `selftest/<case>/<case>.c`" | `.c` 被 C++ 编译器编译，不加 `DVSTACK_C_API` 会在链接期才炸；缺 selftest 会让桥一直等到仿真超时 |
| D6 | C3 要求对应 `.sv` import 该入口符号；bridge 句柄由 env/test 显式赋值 | 入口名由桥在 `build_phase` 里按 `cfg.test_id` 推出（`{test_id}_main`），case 文件不需要引用入口；桥只需 env 赋 `cfg` | 少一处跨文件契约，减少错配面 |
| D7 | `c_cases/<dut>/` 不存在时 `files.f` 与现在逐字节一致 | 框架侧成立（无 ctrl/dispatch 条目、无 `-CFLAGS`、无 C 源）；但 `examples/minimal` 自身在该状态下链接失败，因为它的 `tb/demo/env/demo_pkg.sv` import 了 golden 函数 | 用了 C golden 的仓库必然依赖 C 源；"完全一致"只对不用 golden 的仓库成立 |
| D8 | 重跑 regress/coverage/gate 并记录前后差异 | regress `demo_smoke_20261210_e6ca13_r5`（12:08，4 job / 4 ok）→ `demo_smoke_20261210_250efe`（16:24，**5 job / 5 ok**）；coverage `demo_cov_20261210_07d208` → `demo_cov_20261210_215464`：verdict 同为 pass，code 四项与 functional 数字完全相同（line 100 / toggle 39.56 / branch 100 / expr 100；functional 75%，`cp_addr` 100%、`cp_rdata_match` 50%），未命中 bin 行号由 `demo_pkg.sv:134` 移到 `:182`（文件变长）；gate `demo_gate_20261210_aafd16_r5` → `demo_gate_20261210_31cb38` → 重跑 formal 后 `demo_gate_20261210_408a02`：verdict 同为 PASS、3 条 waiver 不变、warnings 归 0。`signoff/demo.yaml` 与 `coverage/demo.yaml` **未改** | 新增的 c job 不改变既有覆盖点与缺口 |
| D9 | 桥 hook：`c_write32` / `c_read32` | 另加 `wait_ready()`（启动 C 线程前等复位） | C 线程必须在复位释放后才开始打总线 |
| D10 | `dvstack_base_test::build_phase` 顺序未规定 | `clk_rst_vif` 在 `build_env()` **之前**取好 | 用户 env/case 需要把 `clk_rst_vif` 传给桥 |
| D11 | 判定只在 SV 侧 | `flow/run.py` 另加独立检查：case 文件在 `tests/<dut>/c/` 下而 `result.yaml` 的 `c_status != 1` 时强制 FAIL | SV 按名字识别 case 曾出过索引 bug（`substr` 取错段），独立检查不依赖名字解析 |
| D12 | 平台层未指定线程模型 | pthread + 互斥量/条件变量；**Windows/MSVC 不支持** | 本机 macOS/Linux；Windows 需另写平台层 |
| D13 | SystemC/TLM 只写说明 | 同计划（`docs/c_case_guide.md` §9 一句 + spec §16.6） | 本机无 SystemC 工具链 |
