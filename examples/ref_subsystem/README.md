# ref_subsystem —— DvStack 参考示例

行为级参考 subsystem：**APB3 配置通道 + AXI4 数据通道**（同步 FIFO）。它把框架的每一条链路都跑了一遍：
双通道 agent、并发总线（outstanding / 多 ID / 跨 ID 乱序）、C 辅助 case、formal、coverage、signoff gate。

语义真源是 [`design/README.md`](design/README.md)：SV scoreboard 的影子模型与 C golden 都照它实现。

## 五分钟跑通

```bash
cd examples/ref_subsystem
../../.venv/bin/dv sync                       # 拉 UVM（离线时复用 examples/minimal/.tools）
../../.venv/bin/dv lint filelist && ../../.venv/bin/dv lint
../../.venv/bin/dv testplan check
../../.venv/bin/dv run -t refsub_tp01_01_dir_01
../../.venv/bin/dv regress -l regress/testlists/refsub_smoke.yaml --cov
../../.venv/bin/dv coverage
../../.venv/bin/dv formal --config cfg_default
../../.venv/bin/dv gate
```

负向 case 不进 testlist，单独看退出码：

```bash
../../.venv/bin/dv run -t refsub_tp02_04_dir_01   # 期望 FAIL、退出码 1
```

## 两条通道分工

| 通道 | 接口 | 作用 | 组件 |
|---|---|---|---|
| 配置 | APB3（零等待） | ID / SCRATCH / STATUS / CTRL(flush) / MAX_LEN 五个寄存器 | `refsub_apb_if` → agent → scoreboard → coverage；C 侧走 `refsub_c_bridge` |
| 数据 | AXI4（多 ID、outstanding、乱序） | 8 深同步 FIFO 的读写 | `refsub_axi_if` → agent → scoreboard → coverage |

两条通道共享一份影子模型（`refsub_model`）：配置寄存器与 FIFO 计数都在里面，APB scoreboard 与 AXI scoreboard 按事务观测顺序推进同一份模型。C golden（`c_cases/refsub/golden/refsub_golden.c`）是配置寄存器语义的第二份真源，APB scoreboard 读非 STATUS 寄存器时以它为准。

## case 一览

| case | tp | 讲什么 |
|---|---|---|
| `refsub_tp01_01_dir_01` | 01.01 | APB 写 SCRATCH 读回一致；五个寄存器、未映射地址、只读写错误 |
| `refsub_tp01_01_rand_01` | 01.01 | 随机地址读写（含未映射地址与只读寄存器写），scoreboard 按影子模型比对 |
| `refsub_tp01_02_dir_01` | 01.02 | ID / MAX_LEN 只读不可写；AXI 写 2 拍后 STATUS 计数为 2，CTRL flush 后归零 |
| `refsub_tp02_01_dir_01` | 02.01 | 串行单拍入队/出队 + STATUS 计数 + 满 / 空 / 非法参数 / flush 边界 |
| `refsub_tp02_02_dir_01` | 02.02 | 串行突发 `len=1..MAX_LEN` + 部分 `wstrb` |
| `refsub_tp02_03_rand_01` | 02.03 | 并发：多 ID + outstanding + 跨 ID 乱序完成（分阶段安全流量） |
| `refsub_tp02_04_dir_01` | 02.04 | 负向：故意把影子模型期望改错 → mismatch → FAIL、退出码 1 |
| `refsub_tp03_01_c_01` | 03.01 | 激励与自检都在 C 侧，APB 由 C bridge 驱动，agent 只留 monitor |
| `refsub_tp04_01_formal_01` | 04.01 | APB：PENABLE 只在 PSEL 之后、非 access 相无数据、写 SCRATCH 后读回一致 |
| `refsub_tp04_02_formal_01` | 04.02 | AXI：B/R 握手保持、`bid` 顺序 = AW 接受顺序、`rlast` 拍数 = `arlen+1` |
| `refsub_tp04_03_formal_01` | 04.03 | 故意写错的性质必须报反例（`expect: cex`） |

串行 case（02.01 / 02.02）每个事务等响应后才发下一个，所以满 / 空 / 错误 / flush 的精确期望可以严格推算。

## 并发 case 的安全流量

`refsub_conc_vseq` 分阶段跑：写满 → 并发读空 → 补写 → 并发读回。并发阶段只发"安全流量"：

- 写入量 ≤ `DEPTH`，读 beat 总量 ≤ 已完成写入量
- 只用合法参数（不触发 SLVERR）
- 不在 flush 期间发 AXI 事务

原因：并发下服务顺序由 DUT 的轮询仲裁决定，满 / 空 / flush 的精确期望不可预测；这些边界留给串行定向 case。
scoreboard 在并发阶段仍然严格比对数据——写侧按 AW 顺序配对，读侧按 `rid` 配对，数据期望用单一 expected FIFO 按 R beat 到达顺序消费（出队顺序 = 服务顺序）。

`cp_outstanding` / `cp_ooo` 由 monitor 在事务完成瞬间采样：完成时仍在途的事务数 > 1、以及是否还有更早接受却未完成的跨 ID 读事务。

## as-built 结果

| 项 | 结果 |
|---|---|
| smoke 回归 | 11 job（`refsub_smoke.yaml`）全部 `verdict=ok` |
| coverage | line 100.0 / toggle 68.7 / branch 98.15 / expr 95.28；functional 28/28，gaps 0、unregistered 0 |
| formal | 3 case 全 ok：两条 `bounded_pass` + 一条 `expect: cex` |
| gate | PASS（regress / coverage / formal / review 四项），waiver 0 |

toggle 偏低是结构性的：APB 地址高位与未对齐位、`wstrb` 的部分位、AXI 固定信号不会翻转；阈值按实测填写（`coverage/refsub.yaml`），不为凑阈值改设计。

## 目录

```
design/            # 三个 RTL + filelist + 语义表
tb/refsub/         # if / wrapper / top / sva_bind / configs / env(refsub_pkg.sv)
tests/refsub/      # directed / random / c / formal
c_cases/refsub/    # common / golden / selftest
testplan/ regress/ coverage/ formal/ signoff/
```
