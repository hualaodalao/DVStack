# dv formal 使用指南

`dv formal` 用 SymbiYosys（sby）跑形式化属性。你只写两样东西：property 文件和 `formal/<dut>.yaml`；
`.sby`、harness、yosys 脚本、filelist 翻译全部由 dv 生成。

formal 只编 **design + property**，不编 tb / UVM / wrapper / 仿真 case，所以没有仿真器也能跑。

---

## 1. 环境

`dv formal` 启动时校验 `toolchain.yaml` 的 `formal` 组，缺一个就报错：

| 工具 | 校验命令 | 本机验证版本 |
|---|---|---|
| sby | `sby --version` | SBY v0.71 |
| yosys | `yosys -V` | Yosys 0.71+post |
| z3 | `z3 --version` | Z3 5.4.1 |

版本不符默认 warn，`dv --strict formal …` 改成报错。商业 FPV（JasperGold / VC Formal）在同一组里占位，尚未接入。

---

## 2. 五分钟跑通

仓库自带一个自包含例子 `examples/formal_minimal/`（同步 FIFO，design + property + testplan + config 齐全）：

```bash
cd examples/formal_minimal
dv formal                                   # 跑 testplan 里全部 formal case
dv formal --list                            # 只看展开结果，不跑
dv formal -t fifo_tp01_01_formal_01 --mode prove    # 无界证明
dv formal -t fifo_tp01_01_formal_01 --mode cover    # 检查 cover 可达性
```

跑完终端给出三行：

```
[1/2] fifo_tp01_01_formal_01 -> BOUNDED_PASS 0.536s
[2/2] fifo_tp01_02_formal_01 -> CEX 0.376s
formal: fifo_formal_20261209_5d0861_r3: 2/2 ok, 0 bad (0.947s)
  summary: …/formal/results/<run_id>/summary.json
  report:  …/formal/results/<run_id>/report.md
```

打开 `report.md` 判读：

1. **明细表**：每个 case 的 `mode / depth / engine / status / expect / verdict`。`verdict=ok` 表示 status 等于期望，
   期望由 `formal/<dut>.yaml` 决定（默认按 mode：bmc→`bounded_pass`、prove→`proved`、cover→`cover_reached`）。
2. **断言与假设**：列出每个 case 的 assert / assume / cover 标签。**assume 必须人工确认没有过约束**——过约束会让证明变空真。
3. **未达期望**：只列 `verdict=bad` 的 case，给原因、失败断言（标签 + 源位置 + step）、未到达的 cover、trace 路径和复现命令。
4. **反例 / cover 波形**：trace 的绝对路径，用 `dv wave --file <trace.vcd>` 打开。

退出码：全部 case `verdict=ok` 为 0，否则 1。

---

## 3. 你要写什么

### 3.1 property 文件

路径 `tests/<dut>/formal/<dut>_tp<nn>_<mm>_formal_<idx>.sv`，模块名必须等于文件名。规则：

- **只允许 `input` 端口**。property 不驱动 DUT，只观测。
- **端口名必须等于 DUT 顶层端口名或内部信号名**。内部信号（寄存器、指针、memory 元素）可以直接接，
  数组元素写成转义标识符：`input logic [7:0] \mem[0] `（注意转义标识符以空格结尾）。
- **位宽必须与 DUT 一致**，否则 `dv formal` 直接报错（不会静默截断）。
- **不用过去采样系统函数**（`$past` 之类）。需要前一拍的值就自己写显式寄存器，并给初值：
  ```systemverilog
  logic       prev_rst_n = 1'b0;
  logic [7:0] prev_wdata = '0;
  always @(posedge clk) begin
    prev_rst_n <= rst_n;
    prev_wdata <= wdata;
    if (rst_n && prev_rst_n) a_x: assert (rdata == prev_wdata);
  end
  ```
- 断言写在 `always @(posedge clk)` 里并带标签（`a_xxx: assert (...)`），标签会出现在报告里。
- `assume` 只写必要的环境约束，并带标签（`initial a_init_in_reset: assume (!rst_n);`）。
  形式化不约束寄存器初值，涉及"从上电开始"的不变量需要显式复位约束。
- 加 `cover` 证明断言的前提可达（防空真），标签同样会进报告。

最小例子（`examples/formal_minimal/tests/fifo/formal/fifo_tp01_01_formal_01.sv`）：

```systemverilog
module fifo_tp01_01_formal_01 (
  input logic       clk, rst_n, push, pop,
  input logic [7:0] wdata, rdata,
  input logic       full, empty,
  input logic [2:0] wptr, rptr        // DUT 内部信号，位宽与 DUT 一致
);
  logic prev_rst_n = 1'b0;
  logic prev_push  = 1'b0;
  logic prev_full  = 1'b0;
  logic [2:0] prev_wptr = '0;
  wire  [2:0] occ = wptr - rptr;

  initial a_init_in_reset: assume (!rst_n);

  always @(posedge clk) begin
    prev_rst_n <= rst_n; prev_push <= push; prev_full <= full; prev_wptr <= wptr;
    a_occ_bound: assert (occ <= 3'd4);
    if (rst_n && prev_rst_n && prev_push && !prev_full)
      a_wptr_inc: assert (wptr == prev_wptr + 3'd1);
    c_full_reached: cover (rst_n && full);
  end
endmodule
```

### 3.2 `formal/<dut>.yaml`

```yaml
top: sync_fifo            # 必填：DUT 顶层模块名
defaults:                 # 可选，缺省 mode bmc / depth 20 / timeout 600 / engine smtbmc
  mode: bmc
  depth: 20
cases:                    # 可选，按 case 覆盖；键必须是 formal case 名
  fifo_tp01_02_formal_01: {mode: bmc, expect: cex}   # 负向用例：期望报反例
```

未知键、`mode`/`engine`/`expect` 取值非法、`depth`/`timeout` 非正整数都会直接报错。

### 3.3 testplan 登记

case 只能来自 testplan：`method` 含 `formal` 的 testpoint 的 `cases` 列表。`dv formal` 会校验 case 名格式与文件存在。

```yaml
- id: TP-fifo-01.01
  desc: 占用量上界、满空与指针等价
  priority: P0
  method: [formal]
  cases: [fifo_tp01_01_formal_01]
  coverage: []
  configs: all
  status: draft
```

---

## 4. 命令面

```
dv formal [-t <case>]... [--dut <dut>] [--config <cfg>]
          [--mode bmc|prove|cover] [--depth N] [--timeout S]
          [--engine smtbmc|pdr] [--multiclock] [--jobs N] [--list]
```

| 选项 | 含义 |
|---|---|
| `-t/--test` | 只跑指定 case，可重复；不给则跑 testplan 里全部 formal case |
| `--mode` | 覆盖 `formal/<dut>.yaml` 的 mode |
| `--depth` | 覆盖 depth（bmc/prove 的步数，cover 的搜索深度） |
| `--timeout` | 单 case 超时秒数 |
| `--engine` | `smtbmc`（默认）或 `pdr`（`abc pdr`，只允许 `mode prove`） |
| `--multiclock` | 打开 sby `multiclock on`（多时钟设计才需要） |
| `--jobs` | 并行 case 数，默认 1 |
| `--list` | 打印展开结果后退出，不跑 |

`prove` 默认同时挂两个引擎（`smtbmc z3` + `smtbmc --induction z3`）；只挂归纳引擎会得到 `unknown`。

---

## 5. 判定语义

| status | 含义 |
|---|---|
| `proved` | 无界证明（k-induction 或 pdr 闭合） |
| `bounded_pass` | 有界通过：depth 内没有反例。**不等于证明** |
| `cex` | 找到反例 |
| `cover_reached` | cover 全部到达 |
| `cover_unreached` | 有 cover 未到达（常见于 assume 过约束） |
| `unknown` | 引擎没给结论（归纳未闭合） |
| `timeout` | 超过 timeout |
| `error` | 脚本/端口错误，或零断言守卫触发 |

`verdict = (status == expect)`。`expect` 可在 `formal/<dut>.yaml` 的 `cases:` 里按 case 覆盖，
覆盖后 `dv formal` 的退出码跟着期望走——负向用例（`expect: cex`）不会让命令失败。

---

## 6. 常见报错与处理

| 现象 | 原因 | 处理 |
|---|---|---|
| `property 里没有 assert；零 assert 会让 sby 平凡通过` | property 里只有 cover/assume | bmc/prove 至少要一条 assert；只想查可达性就用 `--mode cover` |
| `property 里没有 cover；零 cover 会让 sby 平凡通过` | cover 模式下没有 cover 语句 | 加 `cover`，或换 `--mode bmc` |
| `端口 X 在 DUT 里既不是端口也不是内部信号` | 端口名拼错，或用了层次引用 | 端口名必须等于 DUT 端口或内部信号名；数组元素写 `\mem[0] ` |
| `端口 X 位宽 N 与 DUT 的 M 不一致` | 位宽不匹配（常见于改了 parameter） | 改 property 端口位宽，或换用与该 config 匹配的 property |
| `端口 X 方向是 output；property 模块只允许 input 端口` | property 里声明了 output | 改成 input |
| `design …: -v / -y 在 formal 下不支持` | design filelist 用了库搜索 | 把需要的模块显式写进 filelist |
| `design …: filelist 选项 X 在 formal 下不支持` | filelist 里有 yosys 不认的选项 | 去掉该选项，或把等价逻辑写进 RTL |
| `define 冲突: define X: tb config has …, design … has …` | tb config 与 design filelist 的同名 define 值不同 | 统一取值 |
| `cex` 出现在 step 0/1 | 形式化不约束寄存器初值 | 在 property 里加复位约束（`initial a_init_in_reset: assume (!rst_n);`），或把断言条件加上 `prev_rst_n` |
| `--mode prove` 得到 `unknown` | 归纳不闭合（缺不变量） | 补中间断言加强不变量，或接受 `bounded_pass` 并在 testplan 里说明 |
| 白盒探针"没有驱动"警告 | 内部信号没接到 DUT 实例 | 这是框架生成 harness 的职责，出现即框架 bug，请连 `build/<dut>/<cfg>/formal/<case>/harness.sv` 一起报 |

反例与 cover 波形：`dv wave --file <trace.vcd>`（`--run-dir` 用法不变，仍用于回归产物）。

---

## 7. 契约附录

### 7.1 产物路径

| 内容 | 路径 |
|---|---|
| 生成的 `.sby` / `harness.sv` / `elab.ys` / `elab.json` / `elab.log` | `build/<dut>/<cfg>/formal/<case>/` |
| 运行产物（`logfile.txt`、`engine_*/trace*.vcd`） | `formal/results/<run_id>/<dut>/<cfg>/<case>/` |
| `summary.json` / `report.md` | `formal/results/<run_id>/` |
| 历史 | `formal/results/history.jsonl`（每次运行追加一行） |

每次运行有独立 `run_id`（`<dut>_formal_<YYYYMMDD>_<hash6>`，冲突加 `_rN`），报告里引用的日志不会被后续运行覆盖。

### 7.2 生成形态

`.sby` 只有 `[options]` / `[engines]` / `[script]` 三段，**没有 `[files]`**（脚本里用绝对路径）：

```
[options]
mode bmc
depth 20
timeout 600

[engines]
smtbmc z3

[script]
read_verilog -formal -sv <design files>
chparam -set <NAME> <VAL> <top>      # tb config params: → DUT parameter
hierarchy -top <top>
proc
expose <top>                          # 把内部信号变成端口，供 property 白盒观测
read_verilog -formal -sv <property files> <harness.sv>
prep -top dvstack_formal_top
select -assert-any t:$check           # 零断言守卫
```

filelist 翻译：`+define+X=V` → `-DX=V`，`+incdir+<dir>` → `-I<dir>`，文件路径改写为绝对路径；
`-v` / `-y` 与其它未知选项直接报错。tb config 的 `defines:` 合并进同一组 `-D`，与 design define 冲突即报错。
formal **不编译** tb / UVM / wrapper / tests。

### 7.3 白盒观测为什么这么做

- yosys 的 `read_verilog -formal -sv` **不支持 `bind`**（语法错误）。
- 层次引用（`u_dut.mem[0]`）会被静默当成隐式声明 + 越界取值，得到空真通过；`multiclock on` 下还会给出假反例。
- 因此 dv 用 `expose <top>` 把内部信号变成端口，再生成 harness 把它们接到 property 的同名 input 端口上。
  端口名不存在时 yosys 直接报错，不会静默通过。

### 7.4 空真防线

1. sby 脚本末尾 `select -assert-any t:$check`：elaborate 后没有任何断言单元即 `ERROR`。
2. dv 预检：bmc/prove 模式下 property 没有 assert、cover 模式下没有 cover，直接判 `error` 并跳过 sby。
3. 端口映射校验：方向必须是 input、名字必须命中 DUT 端口或内部信号、位宽必须一致。
4. 报告固定列出每个 case 的全部 assume，需人工确认没有过约束。
5. 建议每个 case 至少一条 `cover`，用 `--mode cover` 确认断言前提可达。

### 7.5 状态映射

| sby 结尾 | bmc | prove | cover |
|---|---|---|---|
| `DONE (PASS)` | `bounded_pass` | `proved` | `cover_reached` |
| `DONE (FAIL)` | `cex` | `cex` | `cover_unreached`（日志里有未到达 cover）或 `cex` |
| `DONE (UNKNOWN)` | `unknown` | `unknown` | `unknown` |
| `DONE (TIMEOUT)` / 外层超时 | `timeout` | `timeout` | `timeout` |
| `DONE (ERROR)` | `error` | `error` | `error` |

### 7.6 参考例子

| 例子 | 覆盖点 |
|---|---|
| `examples/formal_minimal/` | 自包含 sync-FIFO：白盒指针、bmc/prove/cover、负向 `expect: cex`、assume 与 cover 的报告呈现 |
| `examples/minimal/` | 在已有 UVM 例子里加两条 formal case：端口级写后读回 + 复位期间内部寄存器为 0（`\mem[0] ` 探针）、负向 case、参数链（`cfg_narrow` 的 `chparam`） |
