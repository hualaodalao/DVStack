# formal/

`dv formal` 用 sby 跑形式化属性。用户只写两样东西：

- `tests/<dut>/formal/<dut>_tp<nn>_<mm>_formal_<idx>.sv`：property 模块。只允许 input 端口，
  端口名必须等于 DUT 顶层端口名或内部信号名（数组元素写转义标识符），位宽必须一致。
- `formal/<dut>.yaml`：`top:`（DUT 顶层模块名）与默认 `mode` / `depth` / `timeout` / `engine`；
  `cases:` 可按 case 覆盖，并可用 `expect:` 声明期望（例如负向用例 `expect: cex`）。

`.sby`、harness、yosys script 都由 `dv formal` 生成到 `build/<dut>/<cfg>/formal/<case>/`，
运行产物与报告在 `formal/results/`。case 由 `testplan/<dut>_testplan.yaml` 里 `method` 含 `formal`
的 testpoint 展开。写法、判定语义与常见报错见框架仓库的 `docs/formal_guide.md`。
