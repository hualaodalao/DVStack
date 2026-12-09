# S4 RTL 导入契约与 wrapper 模板 — 实施计划（待评审）

> 状态：已完成（as-built）｜ 计划：2026-12-09 ｜ 实施：2026-12-09
> 规范：`docs/framework_spec.md` §3（`tb/<dut>/wrappers/`）、§4.3（design 契约）、§7（tb config `params`/`defines`）、§10（新人路径第 4 步）
> 依赖：S1（`templates/design`、`templates/tb`）、S3（`uvm_lib`、`examples/minimal`）、S6（`dv sync` 递归导入、`dv lint filelist`、合并 filelist 顺序）
> 后续：S9（formal 挂 bind）、S10（参考 subsystem 用 wrapper 接行为级 DUT）

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | S4 范围 | **只做剩下的 ③ wrapper/bind 模板与示例 + ④ 接入指南**；①②（design 契约骨架、`deps.yaml` 递归、`dv lint filelist` 三条规则、spec §4.3）已在 S1/S6 落地，不重做 | 按原计划四条全做 | 重复实现已验证内容只会引入漂移；本 story 验收聚焦"wrapper 模板渲染后可编译 + 示例跑通" |
| T2 | if 模板单一真源 | `hdl/rtl_wrap/` **只放 `wrap` 与 `bind` 两个模板**，不复制 `<dut>_if.sv.tmpl`；README 指向 `templates/tb/if.sv.tmpl`（`dv init` 已渲染的唯一 if 模板） | 两处各放一份 | 现有 `hdl/rtl_wrap/README.md` 列了三个模板但文件都不存在；复制 if 模板必然与 tb 侧分叉 |
| T3 | 参数链 | top 声明 `parameter` → wrapper `parameter` → DUT `parameter`，由 tb config `params:`（verilator `-G` / vcs `-pvalue+`）覆盖 **top** 的 parameter；wrapper 里不写死 DUT 参数、不用 `defparam` | wrapper 内写死参数；或用 `defparam` | `-G`/`-pvalue+` 只作用于顶层模块参数，必须由 top 显式往下传；示例现把 `#(.WIDTH(8), .DEPTH(8))` 写死在 top，需改成参数链 |
| T4 | bind 模板与断言 | bind 示例只用**立即断言**（`assert (cond);`），Verilator backend `build_cmd` 加 `--assert`；并发 SVA 与 covergroup 在模板注释里标注"VCS 生效"，示例不写 | 示例直接写并发 SVA + covergroup | Verilator 5.050 不采集 covergroup（CONTEXT 已记），并发 SVA 支持有限；示例必须本机可编译可验证 |
| T5 | wrapper 约束怎么执行 | **不新增 `dv lint` 规则**；"只做端口映射、不写行为逻辑、不写 class/UVM 组件"写进模板注释 + 接入指南 + `docs/review_checklist.md` | 加 lint 规则强制 | 规则会误伤 bind 文件里的 `always`/断言；wrapper 是结构层，靠评审清单比靠正则可靠 |
| T6 | 端口映射表 | 只作为模板里的**注释表格**（DUT 端口 ↔ if 信号 ↔ 方向/位宽），不做 yaml 映射表、不做自动生成 | 机器可读映射表 + 生成 wrapper | 映射表做成第二真源会与 if/DUT 端口三方漂移；自动生成需要解析 DUT 端口，超出本 story |
| T7 | `dv init` 脚手架 | `tb/<dut>/wrappers/` **不渲染 .sv**（没有真实 DUT 端口），只渲染 `wrappers/README.md`（指向模板与指南）；`<dut>_tb.f` 模板加注释行 `// wrappers/${dut}_wrap.sv`；top 模板改为注释掉的 wrapper 例化；顺带修正 filelist 模板"RTL 在 tb 之后"的过期注释（实际顺序 design → tb → tests） | 渲染一份带 TODO 的 wrapper .sv | 渲染不可编译的 .sv 会让 `dv lint`/`dv build` 在脚手架上直接失败；空目录进不了 git，README 兼作占位 |
| T8 | 端口漏接检查 | 不自动检查；指南给出 `verilator --lint-only -Wall`（VCS: `vcs -lint=all`）手动核对命令 | build 时强制 `-Wall` | `dv build` 用 `-Wno-lint -Wno-fatal`，PINMISSING 不阻断；改成强制会把第三方 VIP/RTL 的既有告警变成阻断，风险大于收益 |
| T9 | 示例改造范围 | `examples/minimal` 把 DUT 例化从 `demo_top` 挪进 `tb/demo/wrappers/demo_wrap.sv`，`demo_top` 只例化 wrapper + 下发 vif；**行为不变** | 另起一个示例仓库 | 现有三条用例（dir PASS / 负向 FAIL / rand N_WRITES=6）与 `dv regress` 4 job 必须保持全绿，作为 wrapper 正确性的回归门禁 |

---

## 1. 目标

1. `hdl/rtl_wrap/` 提供可照抄的 wrapper 与 bind 模板，README 说清与 `templates/tb/if.sv.tmpl` 的分工。
2. `examples/minimal` 用 wrapper 接入 DUT，`dv lint` / `dv lint filelist` / `dv build` / `dv run` / `dv regress` 全绿，行为与 S6/S7 验收一致。
3. 顶层参数经 top → wrapper → DUT 打通，tb config `params:` 能改到 DUT。
4. `docs/design_onboarding.md` 让 design 团队与 dv 侧各有明确动作：filelist 契约、`deps.yaml`、define/参数归属、wrapper 步骤、bind 用法、常见报错对照。

---

## 2. 设计

### 2.1 模板（`src/dvstack/hdl/rtl_wrap/`，不参与编译）

`<dut>_wrap.sv.tmpl`：

```systemverilog
// ${dut} wrapper：把 design 的平铺端口映射到 ${dut}_if。只做端口映射，不写行为逻辑、不写 class。
// 端口映射表（逐行核对，漏接用 `verilator --lint-only -Wall` 查）：
//   DUT 端口        方向  位宽        if 信号        备注
//   clk            in    1          (clk_rst_if)   由 top 从 dvstack_clk_rst_if 引入
//   rst_n          in    1          (clk_rst_if)
//   wr             in    1          dif.wr
//   ...
module ${dut}_wrap #(
  parameter int WIDTH = 8,          // 与 DUT 参数同名，值由 top 传下来
  parameter int DEPTH = 8
) (
  dvstack_clk_rst_if clk_rst_if,
  ${dut}_if          dif
);
  ${dut}_dut #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_dut (
    .clk  (clk_rst_if.clk),
    .rst_n(clk_rst_if.rst_n),
    .wr   (dif.wr)
    // TODO: 按映射表补全
  );
endmodule
```

`bind.sv.tmpl`（实施时断言内容改为"写后读回一致"、不带 parameter override，见 §6）：

```systemverilog
// 断言/覆盖率 bind：挂在 DUT 模块上，不改 DUT 源码。
// 立即断言在 Verilator（需 --assert）与 VCS 都生效；并发 SVA 与 covergroup 仅 VCS 生效。
module ${dut}_sva #(
  parameter int DEPTH = 8
) (
  input logic clk,
  input logic rst_n,
  input logic wr,
  input logic [7:0] addr
);
  always @(posedge clk) begin
    if (rst_n && wr) assert (addr < DEPTH);
  end
endmodule
bind ${dut}_dut ${dut}_sva #(.DEPTH(DEPTH)) u_${dut}_sva (
  .clk(clk), .rst_n(rst_n), .wr(wr), .addr(addr)
);
```

`hdl/rtl_wrap/README.md` 改为：两个模板的用途与照抄步骤、if 模板在 `templates/tb/if.sv.tmpl`、bind 文件放 `tb/<dut>/top/`、指向 `docs/design_onboarding.md`。

### 2.2 示例改造（`examples/minimal`）

```
tb/demo/
├── demo_tb.f                 # 顺序：top/demo_if.sv → wrappers/demo_wrap.sv → env/demo_pkg.sv → top/demo_top.sv
├── wrappers/demo_wrap.sv     # 新增：demo_reg_slave 的平铺端口 → demo_if
├── top/demo_if.sv            # 不变
├── top/demo_top.sv           # 改为：声明 parameter WIDTH/DEPTH → 例化 demo_wrap → config_db 下发 vif
└── top/demo_sva_bind.sv      # 新增：bind 到 demo_reg_slave 的一条立即断言
tb/demo/configs/
├── cfg_example.yaml          # 不变（params 留空，走默认）
└── cfg_narrow.yaml           # 新增：params: {DEPTH: 4}，用于验证参数链
```

`demo_top` 关键变化：

```systemverilog
module demo_top #(
  parameter int WIDTH = 8,
  parameter int DEPTH = 8
);
  ...
  demo_wrap #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_wrap (.clk_rst_if(clk_rst_if), .dif(dif));
  initial $display("demo_top: WIDTH=%0d DEPTH=%0d", WIDTH, DEPTH);   // 供参数链验收
  ...
endmodule
```

### 2.3 参数与 define 归属（写进指南）

| 项 | 归属 | 传递方式 |
|---|---|---|
| DUT 顶层参数 | tb config `params:` | `-G<NAME>=<VAL>` / `-pvalue+<NAME>=<VAL>` 覆盖 `<dut>_top` 的 parameter，再由 top → wrapper → DUT |
| 编译期宏 | tb config `defines:` | `+define+<NAME>=<VAL>`；与 design filelist 的 `+define+` 同名不同值 → `dv build` 报错 |
| 运行期参数 | tb config `plusargs:` | `+DV_PA_<KEY>=<v>`，由 `dvstack_cfg_base` 读取，用户代码不写字面量 |

### 2.4 接入指南 `docs/design_onboarding.md`

1. design 仓库要交付什么：`filelists/<repo>.dv.f` 三条规则、`deps.yaml`、允许的选项（`+define+`/`+incdir+`/`-v`/`-y`）
2. dv 侧登记：`dv.toml [[design]]`（`url`+`ref` 或本地 `path`）→ `dv sync` → `dv lint filelist`
3. 参数与 define 归属（§2.3 表）
4. wrapper 编写步骤：if 声明 → 映射表 → wrapper → top 例化 → `<dut>_tb.f` 顺序
5. bind 挂接：放 `tb/<dut>/top/`，写进 `<dut>_tb.f`；Verilator 立即断言 + `--assert`，并发 SVA/covergroup 仅 VCS
6. 常见报错对照：`dv lint filelist` 三类错误、define 冲突、参数没生效（看 top 的 `$display` 或 `build.log` 里的 `-G`）、端口漏接（`verilator --lint-only -Wall`）
7. 与后续 story 的衔接：bind 里的 covergroup 命名 `cg_<dut>_tp<nn>_<mm>`（S8 对账）、formal property 走 S9

### 2.5 代码改动清单

```
src/dvstack/hdl/rtl_wrap/{wrap.sv.tmpl,bind.sv.tmpl,README.md}        # 新增/改写
src/dvstack/flow/backends/verilator.py                                  # build_cmd 加 --assert
src/dvstack/templates/tb/{top.sv.tmpl,filelist.f.tmpl}                  # wrapper 例化注释 + 顺序注释修正
src/dvstack/templates/project/layout.yaml                               # 渲染 tb/DUTNAME/wrappers/README.md
src/dvstack/templates/project/_meta/wrappers_README.md.tmpl             # 新增
examples/minimal/tb/demo/{wrappers/demo_wrap.sv,top/demo_top.sv,top/demo_sva_bind.sv,demo_tb.f}
examples/minimal/tb/demo/configs/cfg_narrow.yaml
examples/minimal/regress/testlists/demo_smoke.yaml                      # configs 显式 cfg_example
docs/design_onboarding.md、docs/framework_spec.md（§2/§4.3/§9/§10/§11）、docs/review_checklist.md、.agent/CONTEXT.md、plan-verification-framework.md
tests/test_rtl_wrap.py                                                  # 模板渲染与示例结构单测（10 项）
tests/test_flow_build.py、tests/test_init.py                            # 补 --assert 与 wrappers/README.md 断言
```

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ① | `hdl/rtl_wrap/` 两个模板 + README 改写 | 模板含映射表注释、参数链、bind 用法；README 指向 if 模板与接入指南 |
| ② | Verilator backend 加 `--assert` | 立即断言生效；现有三条用例回归无变化 |
| ③ | `examples/minimal` 切 wrapper | `demo_wrap.sv`、`demo_top` 改参数链、`demo_sva_bind.sv`、`demo_tb.f` 顺序、`cfg_narrow.yaml` |
| ④ | 脚手架模板 | top 模板改 wrapper 例化、filelist 模板顺序注释修正 + wrapper 注释行、`wrappers/README.md` 渲染 |
| ⑤ | 文档 | `docs/design_onboarding.md`；spec §3/§4.3/§10；review checklist 补 wrapper 检查项；CONTEXT 与主计划 S4 标完成 |
| ⑥ | 验证 | 单测（模板渲染 + 结构）+ `examples/minimal` 全流程 + 参数链与断言正/负向验证 |

---

## 4. 验收

- [x] `hdl/rtl_wrap/` 有 `wrap.sv.tmpl` 与 `bind.sv.tmpl`，README 不再列不存在的模板，并指向 `templates/tb/if.sv.tmpl` 与 `docs/design_onboarding.md`
- [x] `examples/minimal`：`dv lint` OK、`dv lint filelist` OK、`dv build` 成功；`demo_tb.f` 顺序为 if → wrap → pkg → top（bind 在末尾）
- [x] 行为不变：`dv run -t demo_tp01_01_dir_01 --config cfg_example` PASS rc=0；`demo_tp01_02_dir_01` FAIL rc=1；`demo_tp01_01_rand_01 --seed 7` PASS 且 `compared=6`；`dv regress -l regress/testlists/demo_smoke.yaml` 4/4 ok（rc=0）
- [x] 参数链：`dv run --config cfg_narrow` 的 sim.log 首行 `demo_top: WIDTH=8 DEPTH=4`、编译命令带 `-GDEPTH=4`、仍 PASS；默认 config 为 `DEPTH=8`
- [x] bind：Verilator `build_cmd` 含 `--assert`；正例三条用例不触发断言；临时把 DUT 读口改成 `mem[addr % DEPTH] ^ 8'h01` 后日志出现 `%Error: demo_sva_bind.sv:22: Assertion failed in demo_top.u_wrap.u_dut.u_demo_sva` 并 `Aborting…`，`dv run` rc=1（验证后已回滚）
- [x] 脚手架：`dv init` 新仓库 `tb/<dut>/wrappers/README.md` 存在，`dv sync → lint → lint filelist → build → run` 输出 PASS
- [x] 单测全绿（119 项，原 109 + 新增 10）
- [x] `docs/design_onboarding.md` 覆盖 §2.4 七节；spec / CONTEXT / 主计划 / review checklist 更新为 as-built
- [x] VCS 侧只写不验证：`-pvalue+` 参数链与断言开关在文档里标注未验证

---

## 5. 不做（边界）

- Chisel/BlackBox 对接；端口映射自动生成；机器可读映射表
- design 内部目录/lint/cdc 规定（契约只管 filelist 与 deps.yaml）
- 新增 `dv lint` 规则；build 时强制 `-Wall`/漏接端口阻断
- RAL（S3b）、协议 VIP（S3c）、formal（S9）、覆盖率合并（S8）
- wrapper 内的行为逻辑/时序建模（属 DUT 或 BFM，不属 wrapper）

---

## 6. 实施中修正

1. **模板文件名**：`wrap.sv.tmpl` / `bind.sv.tmpl`（不带尖括号），README 说明复制后的目标文件名 `<dut>_wrap.sv` / `<dut>_sva_bind.sv`。
2. **bind 断言内容**：计划里的 `addr < DEPTH` 与 DUT 的 `mem[addr % DEPTH]` 取模语义冲突——`cfg_narrow`（DEPTH=4）下 addr 5/7 是合法访问。改为"写脉冲结束的下一拍、同地址读回值等于刚写入值"（每条用例都会实际求值）；负向验证相应改为临时改坏 DUT 读口，而不是改 addr。
3. **bind 不带 parameter override**：示例 bind 直接按名连端口；模板注释给出 `#(.DEPTH(DEPTH))` 写法但未进示例，避免未验证写法落在可运行样例里。
4. **断言失败的实际行为**：Verilator 打印 `%Error … Assertion failed` → `Verilog $stop` → `Aborting…`，仿真终止、不写 `DV_RESULT` 与 `result.yaml` → `dv run` 判 FAIL（rc=1）、回归里 kind 为 `crash`（不是走 scoreboard 的 `fail`）。已写进 spec §9 与接入指南。
5. **两个 config 的副作用**：`tb/demo/configs/` 出现第二个 yaml 后，`dv build`/`dv run` 必须显式 `--config`（缺省规则是"多个必须指定"）。smoke testlist 的 `configs` 由 `all` 改为 `[cfg_example]` 保持 4 job、避免多一次全量编译，`cfg_narrow` 只用于核对参数链；examples/minimal README 的命令同步加 `--config`。
6. **模板里不能出现裸 `$`**：`bind.sv.tmpl` 注释原写 `$fatal`/`$finish`，`string.Template` 渲染会当占位符（单测 `KeyError: 'fatal'`）；改为文字描述"仿真结束类系统任务"。
7. **单测落点**：`tests/test_rtl_wrap.py`（模板渲染、wrapper 只做结构、示例 filelist 顺序、参数链、bind 目标、`--assert`）10 项；`tests/test_flow_build.py` 补 `--assert` 断言，`tests/test_init.py` 补 `wrappers/README.md` 断言。
