# hdl/rtl_wrap — 平铺端口 wrapper 与断言 bind 模板（S4）

只放参考模板，不含任何 DUT 代码，不参与编译；`dv init` 不会渲染它们（脚手架没有真实 DUT 端口）。

| 模板 | 复制到 | 作用 |
|---|---|---|
| `wrap.sv.tmpl` | `tb/<dut>/wrappers/<dut>_wrap.sv` | design 交付的平铺端口 → `<dut>_if`，只做端口映射 |
| `bind.sv.tmpl` | `tb/<dut>/top/<dut>_sva_bind.sv` | 断言挂在 DUT 模块上，不改 design 源码 |

interface 模板不在这里：`templates/tb/if.sv.tmpl` 是唯一真源，`dv init` 渲染成 `tb/<dut>/top/<dut>_if.sv`。

## 照抄步骤

1. 把模板里的 `${dut}` 换成 dut 名，`${dut}_dut` 换成 design 顶层模块名。
2. 按模板里的端口映射表逐行核对 DUT 端口与 `<dut>_if` 信号。
3. `wrap` 写进 `tb/<dut>/<dut>_tb.f`（顺序：`<dut>_if.sv` → `<dut>_wrap.sv` → `<dut>_pkg.sv` → `<dut>_top.sv`）；
   `bind` 追加在末尾。
4. 顶层例化 wrapper 并下发 vif；参数链是 `<dut>_top` 的 parameter → wrapper → DUT，
   由 tb config `params:` 经 `-G`（Verilator）/ `-pvalue+`（VCS）覆盖顶层 parameter。
5. `dv lint` → `dv lint filelist` → `dv build` → `dv run -t <case>`。

## 约束

- wrapper 只做端口映射：不写 `always`/`initial`、不写 class、不写 plusarg。
- 用户代码不得出现 `$finish`/`$fatal`/`$value$plusargs`（`dv lint` 会阻断 build）。
- `dv build` 用 `-Wno-lint -Wno-fatal`，漏接端口不阻断；用
  `verilator --lint-only -Wall -f build/<dut>/<cfg>/files.f --top-module <dut>_top` 手动核对。
- 立即断言在 Verilator（`dv build` 固定加 `--assert`）与 VCS 都生效；并发 SVA 与 covergroup 只在 VCS 生效。

完整接入流程见 `docs/design_onboarding.md`。
