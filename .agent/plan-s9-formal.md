# S9 formal 流程（sby）— 实施计划（已完成，as-built）

> 状态：已完成（as-built）｜计划：2026-12-09｜实施：2026-12-09
> 规范：`docs/framework_spec.md` §3（user repo `formal/` 目录）、§9（命令表）、§12（testplan 唯一真源）、§13（formal as-built）、`docs/methodology.md`（formal 门禁）
> 依赖：S1（`templates/`、`dv init` 布局）、S4（design 契约、参数链、bind 挂接经验）、S6（`flow/filelist.py`、`flow/config.py`、`toolchain.yaml`、产物目录约定）
> 后续：S12（gate 汇总 formal 结论）
> 证据：本轮在 `/tmp/s9_smoke` 的实测结论见 §6；`examples/async_fifo_formal/`（未跟踪的既有 spike）只作只读参考
> 手册：`docs/formal_guide.md`；示例：`examples/formal_minimal/`（自包含）、`examples/minimal`（两条 formal case）

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | 范围 | 只做 **sby（开源）流程**：`dv formal` 生成 `.sby` + harness、跑 sby、判定、产出报告；商业 FPV（JasperGold / VC Formal）保持 `toolchain.yaml` 占位 + 文档说明，不实现命令 | 同时做商业 FPV 后端 | 本机只有 sby/yosys/z3，商业工具无法验证；写未验证命令违反"不把未验证项留给用户裁决" |
| T2 | property 接入方式（**最大取舍**） | dv 生成 harness + yosys `expose` 把 DUT 内部信号变端口；property 模块**只允许 input 端口**，端口名必须等于 DUT 端口名或内部信号名（数组元素写转义标识符 `\mem[0] `）；未匹配 → `dv formal` 直接报错，不进求解器 | ① 沿用 S4 的 `bind`；② property 里写层次引用 `u_dut.sig`；③ design 侧 `` `ifdef FORMAL `` include 钩子 | 实测：`bind` 在 yosys 里是语法错误（不可用）；层次引用被当成隐式声明的新 wire，会**静默 vacuous PASS**，也会在 `multiclock` 下产出伪 CEX（毒）；design 侧 include 钩子要求改 design 源码，违反 S4 原则。`expose` + 生成 harness 已实测可连通内部信号，且端口不存在时 yosys **硬报错** |
| T3 | 用户写什么 | 用户只写 **property 文件**（`tests/<dut>/formal/<dut>_tp<nn>_<mm>_formal_<idx>.sv`）+ `formal/<dut>.yaml`（DUT 顶层模块名等）；**不写 `.sby`、不写 harness、不写 yosys script、不写 filelist** | 让用户写 `.sby` | 与"用户不写 filelist / 不写宏字面量"一致；`.sby` 是工具细节，框架生成才能保证 vacuity 守卫与参数翻译不出错 |
| T4 | DUT 顶层模块名从哪来 | `formal/<dut>.yaml` 的 `top:`（必填）；不动 `dv.toml [[design]]` 契约 | `dv.toml [[design]] top=` | formal 只编 design + property，不含 tb/UVM/wrapper，top 与仿真侧 `<dut>_top` 不同；新增 design 契约字段会牵动 S6 已验证的 `dv lint filelist` |
| T5 | 默认模式与引擎 | 默认 `--mode bmc`（`--depth` 默认 20）+ `smtbmc z3`；`--mode prove` 用**两个引擎** `smtbmc z3` + `smtbmc --induction z3`；`--mode cover` 用于检查 assume 是否过约束；`--engine pdr` → `abc pdr`（可选）；求解器固定 z3 | 默认 `prove`；或默认 `abc pdr` | 实测：只给 `smtbmc --induction z3` 会 `DONE (UNKNOWN, rc=4)`，必须 basecase + induction 一起才 `successful proof by k-induction`；spike 在真实 async FIFO 上 `ind_*` 全 RC4、`pdr_h0` 1384s 才 FAIL、ADDR_W=4/DEPTH=30 时 z3 16 分钟只到 step 26 → 无界证明不能当默认；本机 yices/boolector/bitwuzla/cvc5 全缺，只有 z3 |
| T6 | 判定语义 | `status ∈ {proved, bounded_pass, cex, cover_reached, cover_unreached, unknown, timeout, error}`；**bmc 的 PASS 只能记 `bounded_pass`，不得当作 proof**；报告与 `summary.json` 必须区分；S12 gate 只认 `proved` 或"CEX 已处理" | 统一叫 pass/fail | 混成 pass/fail 会让"有界通过"被当成"证明完成"，是 formal 最常见的误用；sby 退出码实测 0=PASS / 2=FAIL(CEX) / 4=UNKNOWN / 16=ERROR |
| T7 | vacuity 守卫（必须做） | ① sby script 末尾固定 `select -assert-any t:$check`；② dv 预检读 yosys JSON，统计 assert/assume/cover 数量与标签，**assert 数为 0 直接失败**；③ property 端口未匹配 DUT 信号 → 报错；④ 报告列出全部 assume 标签，要求人工确认无过约束（配 `--mode cover`） | 只靠 sby 结果 | 实测：零断言设计 sby 照样 `DONE (PASS, rc=0)`；yosys 0.71 里立即断言是 `$check` 单元（不是 `$assert`），守卫必须选 `t:$check` |
| T8 | filelist / 参数 / define 翻译 | design filelist：`+define+X=Y` → `read_verilog -D X=Y`、`+incdir+D` → `-I D`、文件逐个 `read_verilog -formal -sv`；tb config `params:` → `chparam -set <NAME> <VAL> <top>`；tb config `defines:` → `-D`，与 design define 冲突沿用 S6 `define_conflicts` 报错；**`-v` / `-y`（库搜索）在 yosys 无等价 → `dv formal` 明确报错**，不猜；formal 不编 UVM / tb / tests / wrapper | 静默跳过 `-v`/`-y` | 静默跳过会让 formal 少编模块，属性照样"通过"；明确报错可预期。运行期 plusargs 对 formal 不适用（无运行期） |
| T9 | 时钟 | 默认**单时钟**（不加 `multiclock`，yosys-smtbmc 把触发器当全局时钟步进）；`multiclock: true`（yaml 或 `--multiclock`）显式开启；property 内**不要用 `$past`**，用显式 prev 寄存器 | 默认 multiclock | 实测 `multiclock on` 可解析运行，但它改变语义（spike 也用 `multiclock on`）；spike 结论：multiclock 下 `$past` 不可靠 |
| T10 | 与 regress 的关系 | **不改 S7 已验证路径**：`dv formal` 独立命令、独立产物与报告；testlist 不含 formal、`dv regress` 不跑 formal；汇总留给 S12 | 给 testlist 加 formal job 类型 | 判定语义不同（proved / bounded_pass / cex / unknown），塞进 `kind=pass/fail` 会失真；主计划原写"结果汇入回归报告"，本 story 改为独立 formal 报告 |
| T11 | 期望值（负向用例） | `formal/<dut>.yaml` 的 per-case `expect:`（如 `expect: cex`）；缺省按模式推导（bmc→`bounded_pass`、prove→`proved`、cover→`cover_reached`）；`verdict = (status == expect)`，全部 ok 才退出 0 | 在 testplan 里加 `expect` | 与 S7 的 `expect: fail` 同构，但放 yaml 可避免改 `testplan.py` 的键校验 |
| T12 | CEX / cover 波形 | 报告给出 trace 绝对路径（`engine_0/trace.vcd`、`engine_0/trace0.vcd`）；`dv wave` **新增 `--file <vcd>`**，`--run-dir` 行为不变；sby 另产的 `trace_tb.v` / `trace.yw` / `trace.smtc` 只在报告里列出，**不做 CEX 自动重放** | 改 `--run-dir` 去猜 formal 路径 | `--run-dir` 走 `backend.wave_file()`，与 formal 目录结构不同；加显式 `--file` 零回归风险 |
| T13 | lint | 把 `tests/<dut>/formal/**` 纳入 `dv lint` 的**通用禁止项**（`$finish` / `$fatal` / `$value$plusargs` / `$test$plusargs` / config_db 通配），但**不套仿真专属规则**（phase 覆盖、`run_test(`、`<name>_pkg` import）；需要把 `user_files()` 的 formal 排除改成"分派两套规则" | 完全不 lint formal | formal 属性里出现 `$finish` 之类同样会污染流程；分派避免误伤 `assume`/`assert`/`cover` |
| T14 | 示例 | 复用 `examples/minimal`（不新建示例仓库、**不动** `examples/async_fifo_formal/`）：加 `tests/demo/formal/demo_tp01_03_formal_01.sv`（正例：写后读回一致，白盒探 `mem`）+ `demo_tp01_04_formal_01.sv`（负例：`expect: cex`）+ testplan 加 TP-demo-01.03/01.04（`method: formal`）+ `formal/demo.yaml` | 把 spike 的 async FIFO 纳入仓库 | spike 是用户既有未跟踪资产，且在真实设计上 prove/pdr 不可行，不适合当框架验收门禁；`demo_reg_slave` 已在本仓库且参数链可复用 |

---

## 1. 目标

1. `dv formal` 一条命令：读 testplan 里 `method` 含 `formal` 的 case → 生成 `.sby` + harness → 跑 sby → 判定 → 出报告。
2. 用户只写 property 与 `formal/<dut>.yaml`，不碰 `.sby` / harness / yosys script / filelist。
3. 白盒属性可用（`expose`），且**不可能静默 vacuous 通过**（零断言、端口未匹配、define/参数缺失都有硬错误）。
4. 判定语义严格区分 `proved` 与 `bounded_pass`；CEX / cover trace 可直接用 `dv wave --file` 打开。
5. `examples/minimal` 上 bmc / prove / cover 三模式与负向 CEX 全部本机验证；参数链经 `chparam` 打通。

---

## 2. 设计

### 2.1 真源与目录

```
user repo
├── formal/<dut>.yaml                     # formal 设置：top（必填）、defaults、per-case 覆盖
├── tests/<dut>/formal/<dut>_tp<nn>_<mm>_formal_<idx>.sv   # property（唯一用户代码）
├── build/<dut>/<cfg>/formal/<case>/      # 生成物：<case>.sby、harness.sv、elab.json
└── formal/results/
    ├── runs/<dut>/<cfg>/<case>/          # sby 工作目录（sby -d）：src/ model/ engine_0/ logfile.txt
    └── <dut>_formal_<date>_<hash>/{summary.json,report.md} + history.jsonl
```

`formal/<dut>.yaml`：

```yaml
top: demo_reg_slave          # DUT 顶层模块名；formal 只编 design + property
defaults:
  mode: bmc                  # bmc | prove | cover
  depth: 20
  timeout: 600               # 写进 sby [options] timeout，dv 侧再兜一层
  engine: smtbmc             # smtbmc | pdr
  multiclock: false
cases:
  demo_tp01_03_formal_01: {mode: bmc, depth: 20}
  demo_tp01_04_formal_01: {mode: bmc, expect: cex}
```

### 2.2 property 形态与白盒映射

property 模块约定（模板 `templates/testcase/formal_test.sv.tmpl` 需按此改写）：

```systemverilog
// 文件名 = <dut>_tp<nn>_<mm>_formal_<idx>.sv；只允许 input 端口；
// 端口名必须等于 DUT 端口名或内部信号名（数组元素写转义标识符，如 \mem[0] ）；
// 不要用 $past（multiclock 下不可靠），用显式 prev 寄存器。
module demo_tp01_03_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       wr,
  input logic [3:0] addr,
  input logic [7:0] wdata,
  input logic [7:0] rdata,
  input logic [7:0] \mem[0]
);
  logic prev_rst_n = 1'b0, prev_wr = 1'b0;
  logic [3:0] prev_addr = '0;
  logic [7:0] prev_wdata = '0;

  always @(posedge clk) begin
    prev_rst_n <= rst_n; prev_wr <= wr; prev_addr <= addr; prev_wdata <= wdata;
    if (rst_n && prev_rst_n && prev_wr && !wr && addr == prev_addr)
      a_write_readback: assert (rdata == prev_wdata);
  end
endmodule
```

映射规则（dv 预检时逐端口判定，任一不满足即报错退出）：

| property 端口 | 处理 |
|---|---|
| 名字等于 DUT 顶层端口 | harness 里直连 |
| 名字等于 DUT 内部信号（`elab.json` 的 `netnames`） | sby script 里 `expose <top>`，harness 里连到 `p_<name>` |
| 其它 | **ERROR**：提示"端口名必须是 DUT 端口名或内部信号名；数组元素写转义标识符 `\mem[0] `"，不跑求解器 |
| 方向不是 input | **ERROR**："property 模块只允许 input 端口" |

预检（pass 1，纯 yosys，不求解）：

```
read_verilog -formal -sv [-D...] [-I...] <design files>
read_verilog -formal -sv <property files>
write_json build/<dut>/<cfg>/formal/<case>/elab.json
```

dv 从 `elab.json` 取：property 模块端口（名字/方向/位宽）、DUT 端口与内部信号名、模块参数；并统计 `$check` 单元的 FLAVOR（assert / assume / cover）与标签 → assert 数为 0 直接失败。

harness（`harness.sv`，dv 生成）：

```systemverilog
module dvstack_formal_top (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       wr,
  input  logic [3:0] addr,
  input  logic [7:0] wdata,
  output logic [7:0] rdata
);
  wire [7:0] p_mem_0;

  demo_reg_slave u_dut (
    .clk(clk), .rst_n(rst_n), .wr(wr), .addr(addr), .wdata(wdata), .rdata(rdata),
    .\mem[0] (p_mem_0)
  );

  demo_tp01_03_formal_01 u_prop (
    .clk(clk), .rst_n(rst_n), .wr(wr), .addr(addr), .wdata(wdata), .rdata(rdata),
    .\mem[0] (p_mem_0)
  );
endmodule
```

harness 端口位宽取自 `elab.json`；单 bit 端口不写范围。

### 2.3 sby 生成

```ini
[options]
mode bmc            # prove / cover
depth 20
timeout 600
# multiclock on    # 仅当 multiclock: true

[engines]
smtbmc z3                          # bmc / cover
smtbmc z3                          # prove：basecase
smtbmc --induction z3              # prove：induction（两者必须同时给）
abc pdr                            # --engine pdr 时（配合 aigsmt z3）

[script]
read_verilog -formal -sv -DWIDTH=8 -I <incdir> <design files...>
chparam -set DEPTH 4 demo_reg_slave
hierarchy -top demo_reg_slave
proc
expose demo_reg_slave
read_verilog -formal -sv <property files...> harness.sv
prep -top dvstack_formal_top
select -assert-any t:$check

[files]
<design files / property files / harness.sv 的绝对路径>
```

实施时需实测确认的两点（计划里不预设结论）：`chparam` 必须落在 `expose` 之前；`[files]` 遇到同名 basename 时的处理（重名则用 sby 的 `<src> <dst>` 形式或先软链到工作目录）。

调用：`sby -f -d formal/results/runs/<dut>/<cfg>/<case> build/<dut>/<cfg>/formal/<case>/<case>.sby`。

### 2.4 `dv formal` 命令与产物

```
dv formal [--dut D] [--config C] [-t CASE]... [--mode bmc|prove|cover]
          [--depth N] [--timeout S] [--engine smtbmc|pdr] [--multiclock]
          [--jobs N] [--list]
```

- case 集合来自 testplan（`method` 含 `formal` 的 testpoint 的 `cases`）；`-t` 可指定单个/多个；`--list` 只打印展开结果。
- `--config` 走 S6 的 `resolve_config`（多个 yaml 必须显式给），用于 `params:`（→ `chparam`）与 `defines:`（→ `-D`）。
- 工具校验：`sby --version`、`yosys -V`、`z3 --version`；sby 在 `toolchain.yaml` 里是 `optional: true`，但 `dv formal` 下缺失即 ERROR（"只校验本次命令用到的工具"）。
- 默认串行；`--jobs N` 用线程池并行（formal 单 case 可能很慢，默认 1）。
- 退出码：所有 case `verdict` 为 ok → 0，否则 1。
- `summary.json` 形状对齐 S7（`runs[]` + 计数 + `run_id`），便于 S12 汇总；`history.jsonl` 追加一行。

单 case 报告字段：

```
case / testpoint / config / mode / depth / engine / multiclock
status: proved | bounded_pass | cex | cover_reached | cover_unreached | unknown | timeout | error
expect / verdict
asserts: N（标签列表）  assumes: M（标签列表，需人工确认无过约束）  covers: K
elapsed / sby rc / log 路径 / trace 路径（cex、cover_reached 时）/ 失败断言定位（sby summary 行）
```

status 映射（sby 退出码 + 日志）：

| sby 结果 | status |
|---|---|
| `DONE (PASS, rc=0)` + mode prove | `proved` |
| `DONE (PASS, rc=0)` + mode bmc | `bounded_pass` |
| `DONE (PASS, rc=0)` + mode cover | `cover_reached`（未到达的 cover 由日志 `Unreached cover statement` 判 `cover_unreached`） |
| `DONE (FAIL, rc=2)` | `cex` |
| `DONE (UNKNOWN, rc=4)` | `unknown` |
| `DONE (ERROR, rc=16)` | `error`（区分"零断言守卫触发" / "端口或脚本错误"） |
| sby `timeout` 或 dv 外层超时 | `timeout` |

### 2.5 vacuity 守卫（汇总）

1. sby script 固定 `select -assert-any t:$check`（实测零断言 → `ERROR: Assertion failed: selection is empty: t:$check` → sby ERROR）。
2. dv 预检统计 assert 数，0 → 直接失败并提示"property 里没有 assert"。
3. property 端口未匹配 DUT 信号 / 方向非 input → 报错（不进求解器）。
4. 报告列出全部 assume 标签 + 建议用 `--mode cover` 检查过约束。
5. `-v` / `-y` / 未知 filelist 选项 → 明确报错。

### 2.6 filelist / 参数 / define 翻译

复用 `flow/filelist.py::rewrite_filelist`（已把相对路径改写成绝对路径）；formal 侧只取 design 段：

| filelist / config | yosys |
|---|---|
| `+define+NAME=VAL` | `read_verilog -D NAME=VAL` |
| `+incdir+DIR` | `read_verilog -I DIR` |
| 文件 | 逐个 `read_verilog -formal -sv` |
| `-v FILE` / `-y DIR` | **ERROR**（yosys 无库搜索等价；请把需要的模块写进 filelist） |
| 其它 `-` / `+` 选项 | **ERROR**（不猜） |
| tb config `params:` | `chparam -set NAME VAL <top>`（与仿真侧 `-G` / `-pvalue+` 同源，保证两侧参数一致） |
| tb config `defines:` | `-D`；与 design define 同名不同值 → 沿用 `define_conflicts` 报错 |
| tb config `plusargs:` | 不适用（formal 无运行期），报告里注明忽略 |

### 2.7 示例（`examples/minimal`）

```
tests/demo/formal/demo_tp01_03_formal_01.sv   # 正例：写后读回一致（白盒探 \mem[0] 之外的端口即可，另加一条探 mem 的断言）
tests/demo/formal/demo_tp01_04_formal_01.sv   # 负例：assert (rdata == prev_wdata + 8'h01)，expect: cex
formal/demo.yaml                              # top: demo_reg_slave
testplan/demo_testplan.yaml                   # 加 TP-demo-01.03 / TP-demo-01.04（method: formal）
```

`cfg_narrow`（`params: {DEPTH: 4}`）用于验证 `chparam` 生效（生成脚本含 `chparam -set DEPTH 4`）。

### 2.8 代码改动清单

```
src/dvstack/formal/{__init__.py,sby.py,harness.py,result.py,report.py}   # 新增：生成 / 预检 / 运行 / 判定 / 报告
src/dvstack/cli.py                                                       # 注册 dv formal；dv wave 加 --file
src/dvstack/flow/run.py                                                  # open_wave 支持显式文件（--file）
src/dvstack/flow/lint.py                                                 # formal 目录分派通用规则
src/dvstack/toolchain.yaml                                                # formal 组补 yosys / z3 条目
src/dvstack/templates/testcase/formal_test.sv.tmpl                        # 按 §2.2 约定改写（input-only、端口名规则、禁 $past）
src/dvstack/templates/project/_meta/formal_README.md.tmpl + layout.yaml   # dv init 渲染 formal/README.md（不渲染 .sby / .sv）
examples/minimal/{formal/demo.yaml,tests/demo/formal/*.sv,testplan/demo_testplan.yaml,README.md}
docs/formal_guide.md                                                     # 新增：property 写法、白盒映射、模式选择、vacuity 与过约束、CEX 查看
docs/framework_spec.md（§3/§9/§12/§11 changelog）、docs/review_checklist.md、docs/methodology.md（formal 门禁措辞对齐 status）
.agent/CONTEXT.md、plan-verification-framework.md
tests/test_formal.py                                                     # 单测（生成 / 预检 / 映射 / 翻译 / status 映射）
tests/test_flow_lint.py（formal 分派）、tests/test_init.py（formal/README.md）、tests/test_cli_wave.py（--file）
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | 预检与 harness 生成 | `elab.json` 解析、端口映射与报错、`harness.sv` 生成、`-v`/`-y`/未知选项报错 |
| ② | `.sby` 生成与运行 | options/engines/script/files 生成、`chparam`/`-D`/`-I` 翻译、`sby -f -d` 调用、外层超时兜底 |
| ③ | 判定与报告 | status 映射（含 `proved` vs `bounded_pass`）、assert/assume/cover 统计、trace 路径、`summary.json` + `report.md` + `history.jsonl` |
| ④ | `dv formal` CLI + `dv wave --file` | 命令注册、testplan 展开、`--list`、`--jobs`、退出码、工具校验 |
| ⑤ | lint 与脚手架 | formal 目录分派通用规则；`dv init` 渲染 `formal/README.md`；`formal_test.sv.tmpl` 改写；`toolchain.yaml` 补 yosys/z3 |
| ⑥ | 示例 | `examples/minimal` 两个 formal case + `formal/demo.yaml` + testplan 两条 testpoint + README |
| ⑦ | 文档与验证 | `docs/formal_guide.md`、spec / checklist / methodology / CONTEXT / 主计划；单测 + 示例三模式 + 负向 CEX + vacuity 反证 |

---

## 4. 验收（as-built 结果）

- [x] `dv formal --list` 列出 testplan 里两个 formal case；`dv formal` 默认 bmc：正例 `bounded_pass`、负例 `cex`（`verdict` ok），退出码 0
- [x] 负例报告给出 trace 路径且文件存在；`dv wave --file <trace.vcd>` 用 surfer 打开（`open_wave` 改用绝对路径后无 file-watcher 报错）；`dv wave --run-dir` 行为不变
- [x] `dv formal --mode prove`：正例 `proved`（日志含 `successful proof by k-induction`，两个引擎都启动）；默认配置固定双引擎，单测断言 prove 的引擎行
- [x] `dv formal --mode cover`：cover 点 `cover_reached`，报告含 `reached cover statement ... step N`
- [x] 参数链：`dv formal --config cfg_narrow` 生成的 `.sby` 与 `elab.ys` 含 `chparam -set DEPTH 4 demo_reg_slave`，`elab.json` 里 `mem[0..3]`（默认 DEPTH=8 时是 `mem[0..7]`）
- [x] define 冲突：tb config 与 design filelist 同名不同值 → `dv formal` 报错（沿用 S6 `define_conflicts`）；单测 `test_define_conflict_is_flow_error` 覆盖
- [x] vacuity 反证：把 assert 全删 → `dv formal` 报"零断言"错误（不是 PASS）；端口改成不存在的名字 → 报端口未匹配；均由单测覆盖（`test_zero_assert_guard` / `test_unknown_port_is_hard_error`）
- [x] `-v` / `-y`：design filelist 带 `-v`/`-y`/未知选项 → `dv formal` 明确报错；单测 `test_library_search_option_rejected` / `test_unknown_filelist_option_rejected` 覆盖
- [x] `dv lint` 覆盖 `tests/<dut>/formal/`：property 里写 `$finish` 被 ERROR；`assume` / `assert` / `cover` 不被误伤（单测 `LintFormalTest`）
- [x] `dv init` 新仓库有 `formal/README.md`；没有 formal case 时 `dv formal` 给出"testplan 里没有 formal case"提示
- [x] 单测全绿（167 个，含 `tests/test_formal.py` 41 个）
- [x] 文档：spec §3/§4.1/§9/§11 + 新增 §13、review checklist（formal 检查项）、methodology（门禁用 `proved` / `bounded_pass` / `cex` 措辞）、`docs/formal_guide.md`、CONTEXT、主计划 S9 标完成
- [x] `examples/async_fifo_formal/` 保持未跟踪、未修改

### 实施中修正（与原计划的偏差）

| # | 计划写法 | as-built | 原因 |
|---|---|---|---|
| C1 | 每个 case 产物在 `formal/results/runs/<dut>/<cfg>/<case>/` | `formal/results/<run_id>/<dut>/<cfg>/<case>/`，run 目录在执行前分配 | 原路径被多次运行覆盖，报告引用的日志可能属于另一次运行 |
| C2 | 只在 property 实例上接白盒探针 | DUT 实例与 property 实例**两侧**都接 | 只接一侧时探针无驱动（yosys 警告 `used but has no driver`），白盒断言会假失败 |
| C3 | vacuity 预检只查 assert 数量 | 按 mode 查：bmc/prove 要 assert，cover 要 cover | cover 模式下没有 cover 语句会平凡 PASS；纯 cover 的 property 在 bmc 下应报错而不是被零断言守卫误伤 |
| C4 | `Unreached cover statement at (file): (label)` | 实际是 `at <模块路径>: <cell> (<cell>)`，另有 `unreached cover statements:` 汇总块；`step` 可能是 `steps 1, 2` | 按 sby 0.71 源码修正解析 |
| C5 | 参数链验收写"结果与默认 config 不同" | 改为核对 `.sby`/`elab.ys` 的 `chparam` 与 `elab.json` 的 `mem[0..3]` | 两条 property 在两个 config 下结论相同（都是 `bounded_pass`），按结果判差异不成立 |
| C6 | 示例只复用 `examples/minimal` | 另加自包含 `examples/formal_minimal/` | 用户要求"为其增加 example"；`examples/minimal` 依赖 UVM/仿真侧上下文，不适合单独演示 formal 全链路 |
| C7 | `dv wave --file` 直接透传路径 | `open_wave` 先 `resolve()` 成绝对路径 | viewer 以 `wave.parent` 为 cwd 启动，相对路径会失效 |

---

## 5. 不做（边界）

- 并发 SVA（sby 需 Verific/Tabby，本机不可用）、`$past` 支持
- 商业 FPV（JasperGold / VC Formal）命令；只保留 `toolchain.yaml` 占位与文档
- formal 与仿真覆盖率统一、CEX 自动重放成仿真用例
- 把 formal 并入 `dv regress` 调度 / testlist
- 端口映射自动生成、property 自动推断
- 把 `examples/async_fifo_formal/` 纳入仓库或改它
- Lean 等其它证明器

---

## 6. 已实测的 sby / yosys 事实（本轮证据）

环境：`sby 0.71`、`yosys 0.71+post`、`z3`（`/opt/homebrew/bin`）、`yosys-abc` 有；`yices` / `boolector` / `bitwuzla` / `cvc4` / `cvc5` / `abc` 缺。

| # | 事实 | 证据 |
|---|---|---|
| E1 | `read_verilog -formal -sv` **不支持 `bind`** | `prop.sv:24: ERROR: syntax error, unexpected TOK_ID` → `DONE (ERROR, rc=16)` |
| E2 | 层次引用内部信号**静默错误** | `harness2.sv:13: Warning: Identifier \u_dut.mem is implicitly declared` + `Range select out of bounds ... Setting result bit to undef`，断言 **PASS**（vacuous）；在 `multiclock on` 下同一 harness 反而产出**伪 CEX**（`failed assertion harness.u_prop.a_write_readback ... step 3`） |
| E3 | **零断言设计 sby 照样 PASS** | 无断言 property → `DONE (PASS, rc=0)` |
| E4 | 立即断言在 yosys 0.71 是 **`$check`** 单元（不是 `$assert`） | `stat`：`1 $check`；`select -assert-any t:$assert` 在有断言的设计上也报 `selection is empty` |
| E5 | vacuity 守卫可用 | `select -assert-any t:$check` 在零断言时 → `ERROR: Assertion failed: selection is empty: t:$check` → `DONE (ERROR, rc=16)`；有断言时正常通过 |
| E6 | 白盒可行：`expose` + 生成 harness | `read_verilog dut → hierarchy -top dut → proc → expose dut → read_verilog props+harness → prep -top harness`：内部 `\mem[0]` 断言真实求值 → `DONE (FAIL, rc=2)`、`failed assertion harness3.u_prop2.a_int_not_ff at prop2.sv:7.16-7.56 step 1`、`counterexample trace: harness3/engine_0/trace.vcd` |
| E7 | 端口不存在是**硬报错**（不会静默） | `ERROR: Module 'dut' referenced in module 'harness3' in cell 'u_dut' does not have a port named 'mem[0]'`；`expose` 后 memory 展开为 `\mem[0] … \mem[15]` 端口 |
| E8 | bmc 语义与产物 | `mode bmc` + `smtbmc z3` → `DONE (PASS, rc=0)`；性质写错 → `DONE (FAIL, rc=2)` + `counterexample trace: <dir>/engine_0/trace.vcd` + `failed assertion <hier>.<label> at <file>:<line> step N`；产物 `trace.vcd` / `trace.yw` / `trace_tb.v` / `trace.smtc` |
| E9 | prove **必须两个引擎** | 只 `smtbmc --induction z3` → `engine_0 ... returned pass for induction` 但 `DONE (UNKNOWN, rc=4)`；`smtbmc z3` + `smtbmc --induction z3` → `successful proof by k-induction.` → `DONE (PASS, rc=0)` |
| E10 | `abc pdr` 在小设计上可用 | `mode prove` + `abc pdr`（`aigsmt z3`）→ `DONE (PASS, rc=0)`；spike 在真实 async FIFO 上 `pdr_h0` 1384.9s FAIL、`ind_*` RC4 |
| E11 | cover 模式可用 | `mode cover` → `DONE (PASS, rc=0)`、`cover trace: cover2/engine_0/trace0.vcd`、`reached cover statement harness_c.u_propc.c_wr_addr5 at propc.sv:8.16-8.54 step 1` |
| E12 | `[options] timeout` / `multiclock on` 可解析运行 | `timeout 60`、`multiclock on` 均被 sby 接受并跑完 |
| E13 | `-I` / `-D` 翻译可行 | `read_verilog -formal -sv -I inc dut_def.sv`（含 `` `include "defs.svh" ``）读入成功；`-DFOO=1` 正常 |
| E14 | spike 的现实约束（只读参考） | `bmc_h0` 139.8s / `bmc_h5` 234.7s / `bmc_h10` 389.0s PASS；`ind_*` RC4；`pdr_h0` FAIL 1384.9s、`pdr_h5` FAIL 840.4s；ADDR_W=4/DEPTH=30 时 z3 16 分钟只到 step 26；`multiclock on` + 显式 prev 寄存器（不用 `$past`）；`(a - b) <= DEPTH` 用 32-bit 整数会在回绕时误判 |
