# hdl/uvm_lib — 强约束 UVM 骨架（S3 实现）

规定 tb 开发流程，用户只能通过 hook 扩展：

| 基类 | 固化职责 | 用户 hook |
|---|---|---|
| `dvstack_base_test` | 解析 `+DV_CFG`/`+DV_TEST`/`+DV_SEED`、timeout、report 汇总、覆盖率开关、输出 `DV_RESULT` 行 | `build_env()` `set_config()` |
| `dvstack_base_env` | 组件创建顺序、config_db 分发 | `create_components()` `connect_extra()` |
| `dvstack_base_sequence` / `dvstack_virtual_sequencer` | 序列基类、reset 基流程 | `body()` |
| `dvstack_scoreboard_base` | 比对接口、mismatch 计数 | `compare()` |
| `dvstack_coverage_base` | covergroup 基类、testplan ID 关联 | `sample()` |
