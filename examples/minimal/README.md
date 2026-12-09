# examples/minimal — 骨架最小可运行示例

行为级寄存器 DUT + 继承 `hdl/uvm_lib` 的 env，经 `dv` 命令在 Verilator 上端到端输出 `DV_RESULT` 行。不随 wheel 打包。

```
design/rtl/demo_reg_slave.sv        # 8×8bit 寄存器堆：wr/addr/wdata 写，rdata 组合读
design/filelists/demo.dv.f          # design 仓库契约（路径相对仓库根）
dv.toml                             # [[design]] 用 path = "design" 登记本地 design
tb/demo/demo_tb.f                   # tb filelist（路径相对 tb/demo/）
tb/demo/top/demo_if.sv              # clk + wr/addr/wdata/rdata
tb/demo/wrappers/demo_wrap.sv       # 平铺端口 → demo_if，只做端口映射
tb/demo/top/demo_top.sv             # dvstack_clk_rst_if + wrapper + config_db 精确 scope 下发 vif + run_test()
tb/demo/top/demo_sva_bind.sv        # bind 到 DUT 的立即断言（写后读回一致）
tb/demo/env/demo_pkg.sv             # demo_cfg / driver / monitor / agent / scoreboard / coverage / env / 序列
tb/demo/configs/cfg_example.yaml    # plusargs: N_WRITES: 6
tb/demo/configs/cfg_narrow.yaml     # params: DEPTH: 4，用于核对参数链
tests/demo/directed/demo_tp01_01_dir_01.sv    # 定向写 0/3/5/7 → PASS
tests/demo/directed/demo_tp01_02_dir_01.sv    # set_config() 打开 inject_error → mismatch → FAIL
tests/demo/random/demo_tp01_01_rand_01.sv     # 随机写，个数来自 cfg 的 N_WRITES
testplan/demo_testplan.yaml         # TP-demo-01.01 / 01.02
regress/testlists/demo_smoke.yaml
```

## 运行（需要 Verilator 5.050；UVM 源码由 `dv sync` 拉取）

```bash
dv sync                                              # 拉 verilator/uvm 到 .tools/，写 dv.lock
dv lint && dv lint filelist                          # 结构检查 + design filelist 契约
dv build --config cfg_example                        # 生成 build/demo/cfg_example/files.f 并编译
dv run -t demo_tp01_01_dir_01 --config cfg_example   # PASS，退出码 0
dv run -t demo_tp01_02_dir_01 --config cfg_example   # FAIL，退出码 1
dv run -t demo_tp01_01_rand_01 --config cfg_example --seed 7 --wave   # N_WRITES=6 生效，compared=6，产出 trace.vcd
dv run -t demo_tp01_01_dir_01 --config cfg_narrow    # -GDEPTH=4 → 日志首行 demo_top: WIDTH=8 DEPTH=4
dv wave -t demo_tp01_01_rand_01 --config cfg_example --seed 7   # 用 surfer 打开波形
dv regress -l regress/testlists/demo_smoke.yaml      # 4 个 job 并行回归（dir×1 + rand×3 seed），产出 summary.json + report.md
dv regress -l regress/testlists/demo_smoke.yaml --list   # 只看展开结果
```

`tb/demo/configs/` 有两个 yaml 时 `dv build`/`dv run` 必须显式给 `--config`（`dv regress` 按 testlist 的 `configs` 展开）。

产物：`regress/results/runs/demo/<cfg>/<test>_s<seed>/{sim.log,result.yaml,trace.vcd}`（`dv run`）；`regress/results/<dut>_smoke_<date>_<hash>/{summary.json,report.md}` + `runs/demo/<cfg>/<test>_s<seed>/`（`dv regress`）。日志里 `DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<PASS|FAIL>`。`dv testplan check` 在本仓库直接通过。

## 示例里体现的骨架用法

| 用法 | 位置 |
|---|---|
| cfg 子类从 tb config 读参数 | `demo_cfg::apply_cfg()` → `dvstack_plusargs::get_cfg_int("N_WRITES")` |
| test 四个 hook | `demo_tp01_01_dir_01`：`create_cfg` / `build_env`（取 vif、建 env、赋 `env`）/ `run_test_sequence` |
| 负向用例 | `demo_tp01_02_dir_01::set_config()` 置 `inject_error` |
| agent active/passive 与 vif 显式传递 | `demo_agent::create_monitor/create_driver` |
| driver/monitor 的 build 期初始化 | `demo_driver::build_extra()`（建 `exp_ap`、`$cast` cfg） |
| driver 发期望、monitor 发实际、scoreboard 比对 | `drv.exp_ap → sb.exp_imp`，`mon.ap → sb.act_imp` |
| 覆盖率 | `demo_coverage` 的 `cg_demo_tp01_01`（Verilator 不采集，VCS 上生效） |
| 虚拟序列编排 item 序列 | `demo_write_vseq::body()` 在 `denv.agt.sqr` 起 item 序列 |
| 平铺端口 wrapper | `tb/demo/wrappers/demo_wrap.sv`（模板 `hdl/rtl_wrap/wrap.sv.tmpl`） |
| 参数链 top → wrapper → DUT | `demo_top #(WIDTH, DEPTH)` ← tb config `params:` 的 `-G`（`cfg_narrow` 验证） |
| 断言 bind | `tb/demo/top/demo_sva_bind.sv`：`dv build` 固定加 `--assert`；断言失败即终止仿真，无 `DV_RESULT` 行 → 判 FAIL |

## dv init 产物验证

`dv init <path> --dut foo` 生成的 tb 脚手架（if/pkg/top/filelist + `wrappers/README.md`）+ case 模板同样经 `dv sync/build/run` 跑通，输出 `DV_RESULT: ... STATUS=PASS`（`run_test_sequence` 为空 hook）。脚手架 `dv.toml` 的 `[[design]]` 需先填 `url`/`ref`，或改成 `path` 指向本地目录。wrapper 不由 `dv init` 渲染（没有真实 DUT 端口），按 `docs/design_onboarding.md` 手写。
