# design → dv 接入指南（S4）

把 design 仓库接进 dv 流程要做的四件事：交 filelist、登记仓库、写 wrapper、挂 bind。
规范出处：`docs/framework_spec.md` §3（`tb/<dut>/wrappers/`）、§4.3（design 契约）、§7（tb config）。
可运行样例：`examples/minimal/`（`design/` + `tb/demo/wrappers/demo_wrap.sv` + `tb/demo/top/demo_sva_bind.sv`）。

---

## 1. design 仓库要交付什么

- `filelists/<repo>.dv.f`：一个仓库一个 filelist，路径相对仓库根。三条规则由 `dv lint filelist` 检查，违反即阻断 `dv build`：
  1. 不含绝对路径、不含 `..`
  2. 不出现指向其他仓库的 `-f`，不出现 `-pvalue`/`-parameters`（顶层参数归 tb config）
  3. 只允许 `+define+`/`-define`/`+incdir+`/`-v`/`-y` 与文件路径
- `deps.yaml`（有跨仓库依赖时）：`deps: [{name, url, ref}]`，由 `dv sync` 递归解析，同一仓库不同 ref 报错。
- design 内部怎么组织目录、是否做 lint/cdc 不在契约内。

## 2. dv 侧登记

```toml
[[design]]
name = "workerbee"
url  = "git@…/workerbee.git"     # 或 path = "../workerbee"（本地目录，不 clone、不记 commit）
ref  = "v1.3.0"
```

`dv sync` → `dv lint filelist` → `dv build`。`dv.lock` 记录解析结果；`dv build` 按依赖拓扑序（被依赖者在前）把各仓库 filelist 改写成绝对路径并入 `build/<dut>/<cfg>/files.f`。

## 3. 参数与 define 归属

| 项 | 归属 | 传递方式 |
|---|---|---|
| DUT 顶层参数 | tb config `params:` | `-G<NAME>=<VAL>`（Verilator）/ `-pvalue+<NAME>=<VAL>`（VCS）只覆盖 `<dut>_top` 的 parameter，再由 top → wrapper → DUT 往下传 |
| 编译期宏 | tb config `defines:` | `+define+<NAME>=<VAL>`；与 design filelist 的 `+define+` 同名不同值 → `dv build` 报错，同名同值放行 |
| 运行期参数 | tb config `plusargs:` | `+DV_PA_<KEY>=<v>`，由 `<dut>_cfg::apply_cfg()` 经 `dvstack_plusargs::get_cfg_int/get_cfg_str` 读取 |

参数链写法（`examples/minimal` 为例，`cfg_narrow.yaml` 的 `params: {DEPTH: 4}` 验证）：

```systemverilog
module demo_top #(parameter int WIDTH = 8, parameter int DEPTH = 8);   // -GDEPTH=4 改这里
  demo_wrap #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_wrap (.clk_rst_if(clk_rst_if), .dif(dif));
endmodule
```

wrapper 的 parameter 与 DUT 同名、同默认值，wrapper 内不写死数值；`<dut>_if` 的信号位宽要与参数一致。
核对方式：顶层加一行 `$display` 打印 parameter，或看 `build/<dut>/<cfg>/build.log` 里的 `-G`。

## 4. wrapper 编写步骤

模板：`hdl/rtl_wrap/wrap.sv.tmpl`（dvstack 包内，`dv init` 不渲染——脚手架没有真实 DUT 端口）。

1. `<dut>_if` 声明 DUT 自有信号（`templates/tb/if.sv.tmpl` 渲染的 `tb/<dut>/top/<dut>_if.sv`）；clk/rst_n 由 `dvstack_clk_rst_if` 提供。
2. 复制模板到 `tb/<dut>/wrappers/<dut>_wrap.sv`，把 `${dut}` 换成 dut 名、`${dut}_dut` 换成 design 顶层模块名。
3. 按模板里的端口映射表逐行核对：DUT 端口 ↔ if 信号 ↔ 方向/位宽。
4. `<dut>_top` 只例化 wrapper 并下发 vif（config_db 精确 scope `uvm_test_top`），不再直接例化 DUT。
5. 写进 `tb/<dut>/<dut>_tb.f`，顺序：`<dut>_if.sv` → `<dut>_wrap.sv` → `<dut>_pkg.sv` → `<dut>_top.sv`（bind 文件追加在末尾）。
6. `dv lint` → `dv lint filelist` → `dv build` → `dv run -t <case>`。

约束：wrapper 只做端口映射——不写 `always`/`initial`、不写 class、不写 plusarg。

## 5. bind 挂接

模板：`hdl/rtl_wrap/bind.sv.tmpl`，复制到 `tb/<dut>/top/<dut>_sva_bind.sv` 并写进 `<dut>_tb.f`。bind 挂在 DUT 模块上，不改 design 源码；需要跟随 DUT 参数时写 `bind <dut> <dut>_sva #(.DEPTH(DEPTH)) u_<dut>_sva (...)`。

- Verilator：`dv build` 固定加 `--assert`，立即断言生效。断言失败 → 仿真器终止（`%Error … Assertion failed` → `Verilog $stop`），没有 `DV_RESULT` 行 → `dv run` 判 FAIL、回归里 kind 为 `crash`。
- VCS：并发 SVA（`assert property`）与 covergroup 可用；backend 命令未额外加断言开关，默认行为本机未验证（`-assert` 相关选项待有 VCS 的机器上核对）。Verilator 5.050 不采集 covergroup，示例只用立即断言。
- 断言失败不要自己结束仿真：`dv lint` 禁止用户代码出现仿真结束类系统任务。

## 6. 常见报错对照

| 现象 | 原因 | 处理 |
|---|---|---|
| `dv lint filelist` 报 absolute path / `..` / path not found | filelist 违反契约三条 | 按 §1 改 filelist |
| `dv lint filelist` 报 option not allowed | 出现 `-f`/`-pvalue`/`-parameters`/`-G` | 顶层参数移到 tb config `params:` |
| `dv build` 报 `define X: tb config has …, design … has …` | define 同名不同值 | 统一取值，或从 design filelist 去掉该 define |
| tb config 的 `params:` 没生效 | `<dut>_top` 没有同名 parameter，或 wrapper 写死数值 | 按 §3 补参数链 |
| DUT 端口漏接但编译通过 | `dv build` 用 `-Wno-lint -Wno-fatal` | `verilator --lint-only -Wall -f build/<dut>/<cfg>/files.f --top-module <dut>_top` 手动核对 |
| bind 断言没反应 | 仿真器未开断言 | Verilator 由 `dv build` 固定加 `--assert`；VCS 侧断言开关本机未验证 |
| `dv run` 报 `--config required` | `tb/<dut>/configs/` 有多个 yaml | 显式给 `--config`，或合并 config |

## 7. 与后续 story 的衔接

- bind 里的 covergroup 命名 `cg_<dut>_tp<nn>_<mm>[.<coverpoint>]`，与 testplan `coverage:` 对账（S8 覆盖率合并）。
- formal property 走 S9；wrapper 接行为级 DUT 的参考子系统走 S10。
- wrapper 与 bind 都是 `tb/<dut>/` 下的用户文件，`dv lint` 的结构规则同样适用。
