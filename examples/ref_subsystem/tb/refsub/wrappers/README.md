# refsub wrappers

平铺端口 wrapper 放这里：把 design 交付的平铺端口映射到 refsub_if，只做端口映射。

- 模板：dvstack 包内 hdl/rtl_wrap/wrap.sv.tmpl
- 步骤与端口映射表：docs/design_onboarding.md
- 引入方式：写进 tb/refsub/refsub_tb.f，顺序在 refsub_if.sv 之后、refsub_pkg.sv 之前
