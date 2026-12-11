# CONTEXT — ref_subsystem

- 项目类型：DvStack user repo（验证执行仓库），framework 来自 pip 包 `dvstack`
- 仿真器：由 `dv.toml` `project.sim` 决定，版本受 `toolchain.yaml` 约束
- 语言：UVM（SystemVerilog）+ C（DPI golden / 自检查）+ Python（flow）
- DUT：`refsub`；目录结构见 `docs/framework_spec.md` §3
- RTL：不在本仓库；`dv.toml [[design]]` 登记设计仓库，`dv sync` 导入到 `.dv/designs/`
- tb 骨架：test/env/sequence 必须继承 `dvstack_*` 基类，只能实现 hook
- 追溯：testplan `TP-<dut>-<nn>` → case `<dut>_<tp>_<kind>_<nn>` → coverage
- config：`tb/<dut>/configs/<cfg>.yaml`，宏/参数由 dv 自动传，代码里不写字面量
