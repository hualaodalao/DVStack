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
tests/demo/formal/demo_tp01_03_formal_01.sv    # formal：写后读回一致 + 复位期间 \mem[0] 为 0（白盒探针）+ cover
tests/demo/formal/demo_tp01_04_formal_01.sv    # formal 负向：故意写错的读回值，expect: cex
formal/demo.yaml                       # top: demo_reg_slave + 负向用例 expect: cex
testplan/demo_testplan.yaml         # TP-demo-01.01 / 01.02 / 01.03 / 01.04
regress/testlists/demo_smoke.yaml
coverage/demo.yaml                   # scope: [design] + 可达阈值（toggle 30 / functional 75）
signoff/demo.yaml                    # tier: smoke + 三条带期限的 waiver（对应示例自身的三处缺口）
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
dv formal --config cfg_example                     # 2 条 formal case（sby），产出 formal/results/<run_id>/{summary.json,report.md}
dv formal --config cfg_example -t demo_tp01_03_formal_01 --mode prove   # 无界证明
dv formal --config cfg_example -t demo_tp01_03_formal_01 --mode cover   # 确认 cover 可达
dv regress --cov -l regress/testlists/demo_smoke.yaml   # 每个 job 落 coverage.dat
dv coverage                                          # 合并 → scope → testplan 对账 → 阈值，产物在 coverage/results/<run_id>/
dv coverage --annotate                               # 另出 annotate/ 源码标注
dv gate --list                                       # 四项门禁各取哪份数据、有哪些判定项，不写产物
dv gate                                              # 签核门禁：regress/coverage/formal/review，产物在 signoff/results/<run_id>/
```

`tb/demo/configs/` 有两个 yaml 时 `dv build`/`dv run`/`dv formal` 必须显式给 `--config`（`dv regress` 按 testlist 的 `configs` 展开）。

产物：`regress/results/runs/demo/<cfg>/<test>_s<seed>/{sim.log,result.yaml,trace.vcd}`（`dv run`）；`regress/results/<dut>_smoke_<date>_<hash>/{summary.json,report.md}` + `runs/demo/<cfg>/<test>_s<seed>/`（`dv regress`）；`coverage/results/<dut>_cov_<date>_<hash>/{merged.dat,scoped.dat,coverage.info,annotate/,summary.json,report.md}`（`dv coverage`）；`signoff/results/<dut>_gate_<date>_<hash>/{summary.json,report.md}` + `history.jsonl`（`dv gate`）。日志里 `DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<PASS|FAIL>`。`dv testplan check` 在本仓库直接通过。

## 示例里体现的骨架用法

| 用法 | 位置 |
|---|---|
| cfg 子类从 tb config 读参数 | `demo_cfg::apply_cfg()` → `dvstack_plusargs::get_cfg_int("N_WRITES")` |
| test 四个 hook | `demo_tp01_01_dir_01`：`create_cfg` / `build_env`（取 vif、建 env、赋 `env`）/ `run_test_sequence` |
| 负向用例 | `demo_tp01_02_dir_01::set_config()` 置 `inject_error` |
| agent active/passive 与 vif 显式传递 | `demo_agent::create_monitor/create_driver` |
| driver/monitor 的 build 期初始化 | `demo_driver::build_extra()`（建 `exp_ap`、`$cast` cfg） |
| driver 发期望、monitor 发实际、scoreboard 比对 | `drv.exp_ap → sb.exp_imp`，`mon.ap → sb.act_imp` |
| 覆盖率 | `demo_coverage` 的 `cg_demo_tp01_01`（`with function sample()` 形态，Verilator 可采集；coverpoint 引用外层 class 成员会被整组忽略）；`dv coverage` 报告里 `cp_addr` 2/2、`cp_rdata_match` 1/2（`mismatch` bin 只有负向用例 `demo_tp01_02_dir_01` 命中，不在 smoke testlist 里） |
| 虚拟序列编排 item 序列 | `demo_write_vseq::body()` 在 `denv.agt.sqr` 起 item 序列 |
| 平铺端口 wrapper | `tb/demo/wrappers/demo_wrap.sv`（模板 `hdl/rtl_wrap/wrap.sv.tmpl`） |
| 参数链 top → wrapper → DUT | `demo_top #(WIDTH, DEPTH)` ← tb config `params:` 的 `-G`（`cfg_narrow` 验证） |
| 断言 bind | `tb/demo/top/demo_sva_bind.sv`：`dv build` 固定加 `--assert`；断言失败即终止仿真，无 `DV_RESULT` 行 → 判 FAIL |
| formal 白盒探针 | `tests/demo/formal/demo_tp01_03_formal_01.sv`：端口 `\mem[0] ` 接 DUT 内部寄存器（`expose` + 生成的 harness）；bmc/prove/cover 均已跑通，负向 case 用 `expect: cex` |
| formal 参数链 | `dv formal --config cfg_narrow` 生成的 `.sby` 含 `chparam -set DEPTH 4 demo_reg_slave`（tb config `params:` → DUT parameter，不经 `-G`） |
| 签核门禁与 waiver | `signoff/demo.yaml`：`tier: smoke` + 三条 waiver（`TP-demo-01.02` 不在 smoke testlist、`cp_rdata_match` 的 mismatch bin 未命中、formal 只有 depth 20 有界通过）；`dv gate` 结论 PASS（三项 waived + review pass），去掉任一条 waiver 即 FAIL |

## dv init 产物验证

`dv init <path> --dut foo` 生成的 tb 脚手架（if/pkg/top/filelist + `wrappers/README.md`）+ case 模板同样经 `dv sync/build/run` 跑通，输出 `DV_RESULT: ... STATUS=PASS`（`run_test_sequence` 为空 hook）。脚手架 `dv.toml` 的 `[[design]]` 需先填 `url`/`ref`，或改成 `path` 指向本地目录。wrapper 不由 `dv init` 渲染（没有真实 DUT 端口），按 `docs/design_onboarding.md` 手写。
