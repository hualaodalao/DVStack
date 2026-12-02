# hdl/rtl_wrap — 平铺端口 wrapper 模板（S4）

只放模板与示例，不含任何 DUT 代码，不参与编译：

- `<dut>_wrap.sv.tmpl`：design 交付 Verilog 的平铺端口 → SV interface 的 wrapper 模式
- `<dut>_if.sv.tmpl`：interface 模板
- `bind_tmpl.sv.tmpl`：断言/覆盖率 bind 模板

具体 wrapper 由用户在 user repo `tb/<dut>/wrappers/` 按模板编写。
