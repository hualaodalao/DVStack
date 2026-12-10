# examples/formal_minimal — 自包含 formal 例子

一个同步 FIFO（`design/rtl/sync_fifo.sv`，DATA_W=8、DEPTH=4）+ 两条 property，演示 `dv formal` 的完整链路：
白盒观测内部指针、bmc / prove / cover 三种模式、负向用例 `expect: cex`。

不需要仿真器、UVM 或 tb：formal 只编 design + property。

## 目录

```
dv.toml                                   # duts = ["fifo"]，[[design]] path = "design"
design/filelists/fifo.dv.f                # design 契约 filelist
design/rtl/sync_fifo.sv                   # 单时钟、异步复位指针、组合读口
tb/fifo/configs/default.yaml              # tb config（空 defines/params/plusargs）
formal/fifo.yaml                          # top: sync_fifo + 负向用例 expect: cex
testplan/fifo_testplan.yaml               # TP-fifo-01.01 / TP-fifo-01.02（method: formal）
tests/fifo/formal/fifo_tp01_01_formal_01.sv   # 正向：占用量上界、满空等价、指针推进、首拍读回、cover
tests/fifo/formal/fifo_tp01_02_formal_01.sv   # 负向：故意写错的占用量上界
```

## 跑法

```bash
dv formal                                          # 两条 case，期望 2/2 ok
dv formal --list                                   # 只看展开结果
dv formal -t fifo_tp01_01_formal_01 --mode prove   # 无界证明（k-induction）
dv formal -t fifo_tp01_01_formal_01 --mode cover   # 确认 c_full_reached 可达
dv lint                                            # 结构检查（含 tests/fifo/formal/）
dv testplan check                                  # testplan 一致性
```

本机（sby 0.71 + yosys 0.71 + z3 5.4.1）实测：

| case | mode | status | verdict |
|---|---|---|---|
| fifo_tp01_01_formal_01 | bmc depth 20 | `bounded_pass` | ok |
| fifo_tp01_01_formal_01 | prove | `proved`（日志含 `successful proof by k-induction`） | ok |
| fifo_tp01_01_formal_01 | cover | `cover_reached` | ok |
| fifo_tp01_02_formal_01 | bmc depth 20 | `cex`（期望 `cex`） | ok |

## 看点

- **白盒观测**：`wptr` / `rptr` 是 DUT 内部信号，property 直接用同名 input 端口接；`expose` + 生成的 harness 负责接线。
- **位宽必须一致**：`wptr` / `rptr` 声明为 `[2:0]`（`AW = $clog2(4) = 2`）。改了 `DEPTH` 就要同步改 property 位宽，
  否则 `dv formal` 直接报"位宽不一致"，不会静默截断。
- **初始状态**：`initial a_init_in_reset: assume (!rst_n);` 约束第一拍处于复位。去掉它，`a_occ_bound` 会在 step 0 就出反例
  （形式化不约束寄存器初值）。报告的"断言与假设"一节会列出这条 assume，需人工确认没有过约束。
- **防空真**：`c_full_reached: cover (rst_n && full)` 让 `--mode cover` 确认满状态可达。
- **负向用例**：`fifo_tp01_02_formal_01` 断言 `occ <= 3`，写满时 occ=4，sby 给出反例；`formal/fifo.yaml` 里
  `expect: cex` 让它 `verdict=ok`，不影响退出码。反例波形用 `dv wave --file <trace.vcd>` 打开。

写法规则、判定语义与常见报错见 `docs/formal_guide.md`。
