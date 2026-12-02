# examples/minimal — 骨架最小可运行示例

行为级寄存器 DUT + 继承 `hdl/uvm_lib` 的 env，在 Verilator 上端到端输出 `DV_RESULT` 行。S6 flow 的首个验证对象；不随 wheel 打包。

```
rtl/demo_reg_slave.sv          # 8×8bit 寄存器堆：wr/addr/wdata 写，rdata 组合读
tb/demo/top/demo_if.sv          # clk + wr/addr/wdata/rdata
tb/demo/top/demo_top.sv         # dvstack_clk_rst_if + DUT + config_db 精确 scope 下发 vif + run_test()
tb/demo/env/demo_pkg.sv         # demo_cfg / demo_driver / demo_monitor / demo_agent / demo_scoreboard / demo_coverage / demo_env / 序列
tests/demo/directed/demo_tp01_01_dir_01.sv    # 定向写 0/3/5/7 → PASS
tests/demo/directed/demo_tp01_02_dir_01.sv    # set_config() 打开 inject_error → mismatch → FAIL
tests/demo/random/demo_tp01_01_rand_01.sv     # 随机写，个数来自 cfg 的 N_WRITES
tb/demo/configs/cfg_example.yaml             # plusargs: N_WRITES: 6
testplan/demo_testplan.yaml                  # TP-demo-01.01 / 01.02
regress/testlists/demo_smoke.yaml
run_verilator.sh
```

## 运行

```bash
# 依赖：Verilator 5.050；verilator/uvm 源码（默认 $ROOT/.tools/verilator-uvm/src，可用 UVM_SRC 覆盖）
./run_verilator.sh demo_tp01_01_dir_01 1          # PASS，退出码 0
./run_verilator.sh demo_tp01_02_dir_01 1          # FAIL，退出码非 0
./run_verilator.sh demo_tp01_01_rand_01 7         # cfg_example.yaml 的 N_WRITES=6 生效，compared=6
```

结果：`regress/results/<test>/result.yaml`（test/config/seed/status/compared/mismatches/uvm_errors），日志末尾 `DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<PASS|FAIL>`。

## 示例里体现的骨架用法

| 用法 | 位置 |
|---|---|
| cfg 子类从 tb config 读参数 | `demo_cfg::apply_cfg()` → `dvstack_plusargs::get_cfg_int("N_WRITES")` |
| test 四个 hook | `demo_tp01_01_dir_01`：`create_cfg` / `build_env`（取 vif、建 env、赋 `env`）/ `run_test_sequence` |
| 负向用例 | `demo_tp01_02_dir_01::set_config()` 置 `inject_error` |
| agent active/passive 与 vif 显式传递 | `demo_agent::create_monitor/create_driver` |
| driver 发期望、monitor 发实际、scoreboard 比对 | `drv.exp_ap → sb.exp_imp`，`mon.ap → sb.act_imp` |
| 覆盖率 | `demo_coverage` 的 `cg_demo_tp01_01`（Verilator 不采集，VCS 上生效） |
| 虚拟序列编排 item 序列 | `demo_write_vseq::body()` 在 `denv.agt.sqr` 起 item 序列 |

## dv init 产物验证

`dv init /tmp/x --dut foo` 生成的 tb 脚手架（if/pkg/top/filelist）+ case 模板按同样方式编译运行，输出 `DV_RESULT: ... STATUS=PASS`（run_test_sequence 为空 hook）。
