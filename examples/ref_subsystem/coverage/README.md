# coverage/

`dv coverage` 合并各 run 的原生覆盖率 DB，按 scope 过滤、统计，并与 testplan 的 `coverage:` 条目对账。

- `coverage/<dut>.yaml`：`scope:`（design / tb / components；uvm 与 uvm_lib 永远排除）、
  `exclude:`（文件正则）、`thresholds:`（line / toggle / branch / expr / functional）。
  文件不存在时按缺省运行：scope 只有 design、阈值不判定（functional 除外，默认 100）。
- 采集：`dv build` / `dv run` / `dv regress` 加 `--cov`（或在 `dv.toml` 写 `[coverage] enabled = true`）。
  每个 run 的原生 DB 落在自己的 run 目录，dv 只读不改写。
- 收敛：`dv coverage [--run-id ID | --dat FILE] [--config C] [--all-configs] [--annotate] [--list]`，
  产物在 `coverage/results/<run_id>/`：`merged.dat`（全量，工具原生，可再合并）、
  `scoped.dat`（签核口径子集）、`coverage.info`（lcov）、`annotate/`、`summary.json`、`report.md`。
- 退出码：阈值全部达标且没有 testplan 缺口为 0，否则 1。waiver 属 signoff gate 范畴。

Verilator 5.050 的两个坑：coverpoint 引用外层 class 成员时整个 covergroup 被忽略
（`%Warning-COVERIGN`，`dv build --cov` 会告警）；`cover property` 带 `disable iff` 会触发内部错误。
写法、产物分工与后端契约见框架仓库的 `docs/coverage_guide.md`。
