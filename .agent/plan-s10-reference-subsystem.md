# S10 参考 subsystem（refsub）实施计划

状态：已确认范围（配置通道 APB3 + 数据通道 AXI4，AXI4 要 outstanding / 多 ID / 乱序），实施中。
依赖 S3 / S4 / S5 / S6 / S7 / S8 均已完成。

---

## 0. 关键取舍

| # | 取舍 | 决定 | 说明 |
|---|---|---|---|
| T1 | 通道划分 | 配置通道 **APB3**（寄存器/状态）+ 数据通道 **AXI4**（FIFO 读写） | 单一 AXI4-Lite 通道复用价值低 |
| T2 | AXI4 特性 | **outstanding + 多 ID + 跨 ID 乱序**（用户确认要这三项）；INCR 突发、`len ≤ 8`、`size = 4B`、`wstrb` 支持部分字节 | 不做 WRAP/FIXED、窄传输、写数据交织（AXI4 已移除 WID） |
| T3 | 乱序粒度 | **事务级乱序**（跨 ID 事务完成顺序可与 AR 顺序不同，同 ID 保序）；**不做读 beat 级交织** | beat 交织只增加 monitor 复杂度，示范价值相同 |
| T4 | 写响应顺序 | 写响应按 **AW 接受顺序**（不做写响应乱序） | AXI4 规定 W 数据顺序 = AW 顺序，写完成顺序因此固定；强行重排需要人为延迟 |
| T5 | APB 边界 | APB3：`PADDR/PSEL/PENABLE/PWRITE/PWDATA/PRDATA/PREADY/PSLVERR`，零等待 | APB4 的 `PSTRB`/`PPROT` 用不到 |
| T6 | DUT 范围 | 三个 RTL：APB3 配置寄存器、AXI4 从口 FIFO、顶层；不做中断/DMA | 中断/DMA 留给 S11 |
| T7 | 仓库与 dut 名 | `examples/ref_subsystem/`，dut `refsub` | 不污染已签核的 `examples/minimal` |
| T8 | 框架改动 | 零改动优先；确需改动只做最小改动 + 记偏差 + 补单测 | — |
| T9 | 方法覆盖 | dir + rand + c + formal 四类都出 case | 演示分层混合 |
| T10 | 负向 case | 负向 testpoint 定 P2、`coverage: []`、不进 smoke testlist，单独 `dv run` 验证 FAIL 链 | 进 testlist 必然要 regress waiver |
| T11 | 签核目标 | `dv gate` 0 waiver | formal 显式写 `expect`；coverage 条目全部由 smoke 命中 |
| T12 | 脚手架 | `dv init` 生成骨架再扩展 | 顺带验证 init 模板 |
| T13 | C 侧范围 | C 只走 APB 配置通道（写 SCRATCH/CTRL、读 ID/STATUS/MAX_LEN），golden 只实现配置寄存器语义 | 桥 hook 只有 32-bit 单次访问，够不到 AXI4 突发 |
| T14 | 并发流量的数据比对 | 严格比对只在"安全流量"里做；满/空/错误/flush 由串行定向 case 覆盖 | 乱序下 scoreboard 无法预测服务顺序与满空时序 |
| T15 | 文档 | 新增 `docs/reuse_guide.md` | 换 DUT 改哪些文件、双通道怎么搭、agent 换 VIP 的替换点 |

---

## 1. 目标

给出一个端到端可复制的样板：**双通道**（APB3 配置 + AXI4 数据，AXI4 带 outstanding / 多 ID / 乱序）行为级 DUT
→ testplan → dir/rand/c/formal case → regress → coverage → gate 全绿，框架零改动，并沉淀"换一个 DUT 要改什么"的复用指南。

---

## 2. 现状事实（已核实）

- **F1 `dv init` 渲染范围**（`src/dvstack/templates/project/layout.yaml`）：`dv.toml`、`Makefile`、`.gitignore`、`.agent/CONTEXT.md`、
  `tb/<dut>/{top/<dut>_if.sv, env/<dut>_pkg.sv, top/<dut>_top.sv, <dut>_tb.f, configs/cfg_example.yaml, wrappers/README.md}`、
  `c_cases/<dut>/README.md`、`formal|coverage|signoff` 的 README、`testplan/<dut>_testplan.yaml`、
  `regress/testlists/<dut>_smoke.yaml`、`tests/<dut>/random/<dut>_tp01_01_rand_01.sv`。
  **不含** design/、wrapper `.sv`、sva bind、**第二个 if**、`formal/<dut>.yaml`、`coverage/<dut>.yaml`、`signoff/<dut>.yaml`；
  `dv init` 要求目标目录不含 `dv.toml`。
- **F2 `dv sync`**：`project.sim = verilator` 时从 codeload.github.com 拉 verilator/uvm 到 `.tools/verilator-uvm`，
  校验 `src/uvm_pkg.sv` 的 sha256；新仓库首次 sync 需要网络；`.tools/` 已被 `.gitignore` 忽略。
- **F3 design 契约**：本地路径登记（`[[design]] name/path`，`dv.lock` 记 `local = true`）；
  filelist 在 `design/filelists/<dut>.dv.f`，路径相对仓库根，`dv lint filelist` 检查、`dv build` 改写为绝对路径。
- **F4 参数链**：config 的 `params` 经 `-G` 覆盖 top 的 parameter，再传给 wrapper 与 DUT；top 用 `$display` 打印实际 parameter 供核对。
- **F5 driver 基类是串行固化**：`get_next_item → drive_item() → item_done()`；用户只能实现 `drive_item()`，**不能覆盖 phase**。
  → outstanding 必须在 `drive_item()` 里 `fork ... join_none` 起事务线程后立即返回，完成信号走 `cfg` 里的 mailbox；
  并发度由序列侧 fork 的线程数控制。
- **F6 monitor 基类一次调用只送一个事务**：`forever observe(t) → ap.write(t)`。
  → `observe()` 首次调用时 `fork forever sample_cycle(); join_none` 起采样线程（每拍处理各通道、维护 per-ID 状态），
  完整事务投 mailbox；`observe()` 主体阻塞 `mbx.get(t)`。
- **F7 scoreboard 基类是单 FIFO exp/act 即时比对**，`write_exp`/`write_act` 非 virtual、imp 名字固定。
  → APB 用标准用法；AXI 继承 `dvstack_scoreboard_base` 但**不用它的 exp_imp/act_imp**，在构造函数里自建 analysis imp，
  自己实现 per-ID 匹配，mismatch/compared 用 `dvstack_metrics` 记账。
- **F8 env / agent 是 hook-only**：`dvstack_base_env.create_components()` / `connect_extra()`；
  `dvstack_agent_base #(REQ,RSP)` 提供 `create_monitor()` / `create_sequencer()` / `create_driver()`；两个 agent 并存无框架限制。
- **F9 lint 约束**：`tests/<dut>/{directed,random,c}` 每个文件恰好一个类、类名 = 文件名、继承链落到 `dvstack_base_test`；
  不得覆盖任何 phase；`run_test()` 只允许在 `tb/<dut>/top/<dut>_top.sv`；`uvm_config_db` scope 不得含通配符；
  禁用 `$finish` / `$fatal` / `$value$plusargs` / `$test$plusargs`；`tests/<dut>/formal/` 豁免单类与 phase 规则。
- **F10 C 侧契约**：`c_cases/<dut>/{common,golden,selftest/<case>/<case>.c}`，入口 `<case>_main`，DPI 可见符号带 `DVSTACK_C_API`，
  结论只认 `dv_status(DV_STATUS_PASS|FAIL)`；lint C1–C6；`import "DPI-C"` 只允许在 `tb/<dut>/**`；
  桥四 hook，桥每拍只 poll 一次；`flow/run.py` 对 `tests/<dut>/c/` 下的 case 强制要求 `c_status: 1`。
- **F11 formal**：`formal/<dut>.yaml` 的 `top` + `defaults` + `cases`，只编 design + property；
  property 模块**只允许 input 端口**，端口名必须等于 DUT 端口名或内部信号名（数组元素写转义标识符），位宽必须一致；
  sby 脚本固定 `hierarchy -top` → `proc` → `expose <top>`；DUT 端口方向只支持 input/output；不用 bind、不用 `$past`；
  不写 `expect` 的 bounded_pass 会触发 `formal_undeclared`（需 waiver）。
- **F12 coverage**：`coverage/<dut>.yaml` 的 `scope`（缺省只统计 design）+ `thresholds`；P0/P1 testpoint 登记的 coverage 条目
  必须在 functional rows 里出现且 `hit == total`，否则 gate 报不达标；`unregistered` / `coverign` 只报告不阻断。
- **F13 gate**：`signoff/<dut>.yaml`（tier / gates / waivers）；regress 门禁要求每个含 dir/rand/c 的 **P0/P1** testpoint
  至少一个 `verdict=ok` 的 job，且 `testlist.sha256` 等于当前 testlist；review 门禁要求 `status` ∈
  `(draft < reviewed < passing < covered < signed)` 且 ≥ `reviewed`。
- **F14 VIP 现状**：`components.yaml` 的 `vip.axi` filelist `hdl/vip/axi/axi.f` 不存在（`src/dvstack/hdl/vip/` 只有 README.md）；
  `flow/sync.py` / `flow/filelist.py` 已实现 `kind: vip` 的加载/filelist/lock。
- **F15 环境**：verilator 5.050（`--binary` 隐含 `--timing`，delay 与 fork/join_none 可用）/ surfer / sby 0.71 / yosys 0.71 / z3 5.4.1；
  `dv` 只用 `.venv/bin/dv`；单测 `cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"`（当前 252 项全绿）。
- **F16 命令面**：`dv init <path> --dut <dut>`；`dv lint [structure|filelist]`；`dv build`/`dv run -t <case> [--config] [--seed]`；
  `dv regress -l <testlist> [--cov] [--jobs]`；`dv coverage [--config]`；`dv formal [--config] [-t]`；`dv gate [--tier]`；
  `dv testplan check|md`。

---

## 3. 设计

### 3.1 目录（`examples/ref_subsystem/`）

```
dv.toml  dv.lock  Makefile  .gitignore  .agent/CONTEXT.md  README.md
design/
├── README.md                        # 寄存器映射 + APB/AXI 语义表：SV scoreboard 与 C golden 的唯一真源
├── filelists/refsub.dv.f
└── rtl/{refsub_apb_regs.sv, refsub_axi_fifo.sv, refsub_subsys.sv}
tb/refsub/
├── refsub_tb.f
├── top/{refsub_apb_if.sv, refsub_axi_if.sv, refsub_top.sv, refsub_sva_bind.sv}
├── wrappers/refsub_wrap.sv
├── configs/{cfg_default.yaml, cfg_narrow.yaml}
└── env/refsub_pkg.sv
tests/refsub/{directed,random,c,formal}/*.sv
c_cases/refsub/{common,golden,selftest/refsub_tp03_01_c_01}
testplan/refsub_testplan.yaml
regress/testlists/refsub_smoke.yaml
formal/refsub.yaml  coverage/refsub.yaml  signoff/refsub.yaml
```

### 3.2 DUT（行为级，不碰真实 RTL）

参数：`AW = 8`（APB 地址位宽）、`DW = 32`、`DEPTH = 8`（FIFO 深度，2 的幂）、`MAX_LEN = 8`、`IDW = 2`（4 个 ID）、`MAX_OUT = 4`。

**`refsub_apb_regs.sv`** — APB3 从口 + 配置/状态寄存器

| 偏移 | 名称 | 访问 | 语义 |
|---|---|---|---|
| 0x00 | ID | RO | 常量 `0x5245_4653` |
| 0x04 | SCRATCH | RW | 复位 0 |
| 0x08 | STATUS | RO | bit0 empty、bit1 full、bit[15:8] count（读时快照） |
| 0x0C | CTRL | RW | bit0 写 1 清空 FIFO（自清零） |
| 0x10 | MAX_LEN | RO | 常量 `MAX_LEN` |

时序：setup 相（`PSEL=1, PENABLE=0`）→ access 相（`PENABLE=1`）；`PREADY` 常 1；写数据在 access 相采样；
`PSLVERR` 只在 access 相有效；未映射地址读写都 `PSLVERR=1`、读回 0。

**`refsub_axi_fifo.sv`** — AXI4 从口 + 同步 FIFO（`DEPTH × DW`）

写通道（outstanding + 多 ID，响应按 AW 顺序）：

- `awready = (写队列占用 < MAX_OUT)`；`aw` 握手按接受顺序入**全局写队列**（记 `id/addr/len/size/burst`）。
- `wready = 存在已接受但数据未收完的写事务`（W 至少滞后 AW 一拍）；W beat 按 AW 顺序归属队首事务；
  `wlast` 收齐后事务标记完成。
- B 通道：按 **AW 接受顺序** 发响应，`bid` = 队首 `awid`；`bvalid` 保持到 `bready`，`bresp` 在 `bvalid` 期间稳定。
- 错误（只影响该事务的 `bresp = SLVERR`，不破坏指针）：`len > MAX_LEN`、`size != 2`、`burst != INCR`、
  地址越出数据窗口 → 事务不执行；`wstrb` 非全 1 的 beat 不入队；FIFO 满的 beat 丢弃。

读通道（outstanding + 多 ID + 跨 ID 乱序）：

- `arready = (读在途事务数 < MAX_OUT)`；`ar` 握手按 `arid` 入 **per-ID 队列**（记 `addr/len/size/burst`）。
- R 通道：**跨 ID 轮询仲裁**——从上次指针的下一个 ID 开始找第一个有 pending 读事务的 ID，选中后连续发完该事务全部 beat
  （不做 beat 级交织），`rvalid` 保持到 `rready`，最后一拍 `rlast = 1`，`rid` = 该事务 id。
  → 同 ID 保序、跨 ID 乱序完成、多个读事务可同时在途。
- 错误（每拍 `rresp = SLVERR`）：非法参数 → 事务不执行、`rdata = 0`；FIFO 空 → 该 beat `rdata = 0`、指针不动。

`flush`（CTRL.bit0）优先于同拍 AXI 写；`STATUS` 是读时快照。

**`refsub_subsys.sv`** — 顶层，例化两者并连线（`flush` / `full` / `empty` / `count`）。

### 3.3 tb

- `refsub_apb_if.sv` / `refsub_axi_if.sv`：两组总线信号 + `clk` 引用（第二个 if 手写）。
- `refsub_wrap.sv`：平铺端口 → 两个 if，只做端口映射；`AW`/`DW`/`DEPTH`/`MAX_LEN`/`IDW`/`MAX_OUT` 透传；端口映射表逐行注释。
- `refsub_top.sv`：`clk_rst_if` + 两个 if + wrapper + `uvm_config_db` 精确 scope（`"uvm_test_top"`）下发
  `clk_rst_vif` / `apb_vif` / `axi_vif` + `run_test()` + parameter `$display`。
- `refsub_sva_bind.sv`：bind 断言（APB：`PENABLE` 只在 `PSEL` 之后；AXI：`awvalid`/`wvalid`/`bvalid`/`arvalid`/`rvalid`
  保持到 ready、`resp` 只取 OKAY/SLVERR），Verilator `--assert` 下跑。
- `refsub_pkg.sv`：
  - txn：`refsub_apb_txn`（write/addr/data/rdata/slverr）、`refsub_axi_txn`（is_write/id/addr/len/size/burst/data[]/rdata[]/resp）。
  - cfg：`refsub_cfg`（`n_items` / `n_burst` / `n_out` 经 `+DV_PA_*` 读；内含并发完成 mailbox）。
  - APB 侧：driver（setup → access → `PREADY` 采样）、monitor（access 相 `PREADY` 拍采样）、agent、item sequence。
  - AXI 侧：
    - driver：`drive_item()` 内 `fork ... join_none` 起事务线程后立即返回（AW/W/B 或 AR/R 全过程），
      完成记录投 `cfg` mailbox；并发度由序列 fork 的线程数（≤ `MAX_OUT`）控制。
    - monitor：`observe()` 首次调用起采样线程（每拍处理 AW/W/B/AR/R，维护全局写队列与 per-ID 读队列，
      完整事务投 mailbox），主体 `mbx.get(t)`。
    - agent、item sequence（并发线程 + 等 mailbox 完成记录）。
  - scoreboard：
    - APB：`dvstack_scoreboard_base #(refsub_apb_txn)` 标准 exp/act。
    - AXI：继承 `dvstack_scoreboard_base` 但自建 analysis imp；写侧全局 AW 顺序队列（校验 W beat 归属、`bid` 顺序、
      `bresp`），读侧 per-ID pending 队列（校验 `rid`/`rlast`/拍数）+ 全局 expected data FIFO（按 R beat 到达顺序消费，
      校验 `rdata`/`rresp`）；mismatch/compared 走 `dvstack_metrics`。
  - coverage：`cg_refsub_tp01_01`（`cp_addr`/`cp_slverr`/`cp_rw`）、
    `cg_refsub_tp02_01`（`cp_len`/`cp_resp`/`cp_strb`/`cp_full`/`cp_empty`/`cp_flush`）、
    `cg_refsub_tp02_03`（`cp_id`/`cp_outstanding`/`cp_ooo`/`cp_burst`）。
  - `refsub_c_bridge`：`wait_tick()` = 一拍；`c_write32`/`c_read32` 走 APB3 两相时序，期望写进 APB scoreboard 的 `exp_imp`。
  - env（`create_components()` / `connect_extra()`）、vseq（编排 APB 配置 + AXI 事务）。
- configs：`cfg_default.yaml`（`plusargs: { N_ITEMS: 8, N_BURST: 8, N_OUT: 4 }`）、`cfg_narrow.yaml`（`params: { DEPTH: 4 }`）。

### 3.4 testplan 与 case

字段与 `examples/minimal/testplan/demo_testplan.yaml` 一致，不新增键；`status: passing`。

| Feature | testpoint | P | method | 内容 | coverage |
|---|---|---|---|---|---|
| F1 APB 配置通道 | TP-refsub-01.01 | P0 | dir, rand | 写 SCRATCH 读回一致；随机地址读写（含未映射地址） | `cg_refsub_tp01_01.cp_addr` `.cp_slverr` `.cp_rw` |
| | TP-refsub-01.02 | P1 | dir | ID / MAX_LEN 只读、CTRL flush 后 STATUS 变化 | — |
| F2 AXI4 数据通道 | TP-refsub-02.01 | P0 | dir | **串行**单拍（`len=0`）入队/出队 + STATUS 计数 + 满/空/非法参数/flush 边界 | `cg_refsub_tp02_01.cp_len` `.cp_resp` `.cp_strb` `.cp_full` `.cp_empty` `.cp_flush` |
| | TP-refsub-02.02 | P0 | dir | **串行**突发 `len=1..8` + 部分 `wstrb` | — |
| | TP-refsub-02.03 | P0 | rand | **并发**：多 ID + outstanding + 跨 ID 乱序（分阶段安全流量） | `cg_refsub_tp02_03.cp_id` `.cp_outstanding` `.cp_ooo` `.cp_burst` |
| | TP-refsub-02.04 | P2 | dir | 负向：故意期望错 → mismatch → FAIL 且退出码非 0 | — |
| F3 C 自检查 | TP-refsub-03.01 | P1 | c | C 线程走 APB 写 SCRATCH/CTRL、读 ID/STATUS/MAX_LEN，由 C golden 比对 | — |
| F4 形式化 | TP-refsub-04.01 | P0 | formal | APB 协议（`PENABLE` 只在 `PSEL` 之后）+ 写 SCRATCH 后同地址读回一致 | — |
| | TP-refsub-04.02 | P0 | formal | AXI 握手保持 + `bid` 顺序 = AW 接受顺序 + `rlast` 拍数 = `arlen+1` | — |
| | TP-refsub-04.03 | P1 | formal | 故意写错的性质必须报反例（`expect: cex`） | — |

case 文件（命名 `<dut>_tp<nn>_<mm>_<kind>_<idx>`）：

- `tests/refsub/directed/`：`refsub_tp01_01_dir_01`、`refsub_tp01_02_dir_01`、`refsub_tp02_01_dir_01`、
  `refsub_tp02_02_dir_01`、`refsub_tp02_04_dir_01`（负向）
- `tests/refsub/random/`：`refsub_tp01_01_rand_01`、`refsub_tp02_03_rand_01`
- `tests/refsub/c/`：`refsub_tp03_01_c_01`
- `tests/refsub/formal/`：`refsub_tp04_01_formal_01`、`refsub_tp04_02_formal_01`、`refsub_tp04_03_formal_01`

**并发 case 的"安全流量"分阶段**（保证 scoreboard 能严格比对）：
阶段 1 写入至多 `DEPTH` 个字（等全部 B）；阶段 2 fork `N_OUT` 个线程并发多 ID 读（读 beat 总量 ≤ 已完成写入量）；
阶段 3 补写再读。并发阶段不触发满/空/非法参数/flush。

### 3.5 C 侧（只走 APB 配置通道）

- `c_cases/refsub/common/refsub_regs.h`：寄存器偏移与 STATUS 位定义（与 `design/README.md` 同源）。
- `c_cases/refsub/golden/refsub_golden.c`：`refsub_model_write` / `refsub_model_read`，只覆盖配置寄存器语义。
- `c_cases/refsub/selftest/refsub_tp03_01_c_01/refsub_tp03_01_c_01.c`：读 ID / MAX_LEN 核对常量 → 写 SCRATCH 若干值并读回比对
  → 读未映射地址 → `dv_status(DV_STATUS_PASS | DV_STATUS_FAIL)`。

### 3.6 formal

```yaml
top: refsub_subsys
defaults: {mode: bmc, depth: 20}
cases:
  refsub_tp04_01_formal_01: {mode: bmc, depth: 20, expect: bounded_pass}
  refsub_tp04_02_formal_01: {mode: bmc, depth: 20, expect: bounded_pass}
  refsub_tp04_03_formal_01: {mode: bmc, expect: cex}
```

property 只写 input 端口（端口名 = DUT 端口名或内部信号名，位宽一致），immediate assert/cover，手写 `prev_*` 寄存器；
白盒靠 `expose`；只用 `cfg_default`。性质限制为局部不变式，`depth: 20` 够；不够再调。

### 3.7 coverage / regress / signoff

- `coverage/refsub.yaml`：`scope: [design]`、`exclude: []`；阈值按实测填写（初值 line 90 / branch 80 / expr 70 / functional 100，
  toggle 按实测），目标 gaps = 0、unregistered = 0。
- `regress/testlists/refsub_smoke.yaml`：`tier: smoke`，`defaults: {configs: [cfg_default], seeds: 1}`；
  含 tp01_01 dir、tp01_01 rand（seeds 3）、tp01_02 dir、tp02_01 dir、tp02_02 dir、tp02_03 rand（seeds 3）、tp03_01 c；
  **不含**负向 tp02_04。
- `signoff/refsub.yaml`：`tier: smoke`，`waivers: []`。

### 3.8 文档

- `examples/ref_subsystem/README.md`：五分钟跑通 + 每条 case 讲什么 + 两条通道分工 + 并发 case 的安全流量说明。
- `docs/reuse_guide.md`：换 DUT 要改的文件清单、双通道怎么搭（多一个 if + 多一个 agent + 多一次 config_db 下发）、
  "自写 agent 换成 VIP（S3c）"的替换点、**并发总线时 driver/monitor/scoreboard 的做法**。
- `docs/framework_spec.md` 补 S10 档位与示例指针；`.agent/CONTEXT.md` 与 `plan-verification-framework.md` 更新 S10 状态。

---

## 4. 任务（8 个，每个可独立验证）

1. **脚手架 + DUT**：`dv init examples/ref_subsystem --dut refsub` → 写 `design/`（三个 RTL + filelists + README 语义表）
   → `dv sync` / `dv lint filelist` / `dv lint` 通过。
2. **APB 通道**：`refsub_apb_if` / wrapper / top / apb agent / 寄存器 scoreboard / configs → TP-refsub-01.01 dir PASS。
3. **AXI 串行基础**：axi if + 串行 driver/monitor + 严格 scoreboard（满/空/错误/flush/突发/部分 `wstrb`）
   → TP-refsub-02.01 / 02.02 dir PASS。
4. **AXI 并发**：先做最小 spike 验证 `fork ... join_none` + mailbox（一条并发写 + 一条并发读），再实现并发 driver、
   per-ID monitor 重组、per-ID scoreboard、并发 coverage → TP-refsub-02.03 rand PASS。
5. **testplan 全量 + 负向 + smoke testlist** → `dv testplan check` / `dv lint` / `dv regress` 全 ok；负向 `dv run` 退出码非 0。
6. **C 侧**：common / golden / selftest + APB bridge → c case PASS（`c_status: 1`）。
7. **formal**：3 条 property + `formal/refsub.yaml` → `dv formal --config cfg_default` 全 ok（含 `expect: cex`）。
8. **收敛与文档**：`dv regress --cov` → `dv coverage` → `dv gate` 0 waiver；`docs/reuse_guide.md` +
   spec / CONTEXT / 主计划更新；全量单测仍绿。

---

## 5. 验收（逐条可执行）

- A1 `dv sync` 成功，`dv.lock` 记录 uvm 与 design（local）。
- A2 `dv lint filelist`、`dv lint`、`dv testplan check` 全 OK。
- A3 两个 config 都能 `dv build`；`cfg_narrow` 的 `DEPTH=4` 在 build.log 与 top `$display` 里生效。
- A4 dir / rand / c case 单独 `dv run` 全 PASS；负向 case `dv run` FAIL 且退出码 1。
- A5 仿真过程中 `refsub_sva_bind` 的 APB / AXI 断言零触发。
- A6 并发 case 里确实观察到 outstanding > 1 与跨 ID 乱序完成（`cp_outstanding` / `cp_ooo` 命中）。
- A7 `dv regress -l regress/testlists/refsub_smoke.yaml --cov` 全部 job `verdict=ok`。
- A8 `dv coverage` verdict=pass，gaps = 0、unregistered = 0（后两项不阻断门禁，但作为目标）。
- A9 `dv formal --config cfg_default` 全部 verdict=ok（含 `expect: cex` 的负向）。
- A10 `dv gate` verdict=PASS，waivers used 0，warnings 0。
- A11 框架改动为零，或每处改动都有偏差记录 + 对应单测；全量单测全绿。
- A12 `docs/reuse_guide.md` 给出换 DUT 的改动文件清单、双通道搭法、并发总线做法与 VIP 替换点。
- A13 `examples/async_fifo_formal/` 保持未跟踪、未修改。
- A14 前后数字（regress job 数、coverage 各指标、gate 结论）写进本计划的 as-built 段。

---

## 6. 不做

- 不做读 beat 级交织（AXI4 允许跨 ID 交织 R beat）。
- 不做写响应乱序（W 数据顺序 = AW 顺序，写完成顺序固定）。
- 不做 WRAP/FIXED 突发、窄传输（`size != 2`）、写数据交织（AXI4 已移除 WID）、`AxLOCK` 独占访问、
  `AxCACHE`/`AxPROT`/`AxQOS` 语义（接常数）。
- 不做 APB4（`PSTRB` / `PPROT`）。
- 不做中断 / DMA / 多从口（S11）。
- 不引入 `vip.axi`（S3c 未做，filelist 不存在）。
- 不让 C 侧访问 AXI4 数据通道（桥 hook 只有 32-bit 单次访问）。
- 不改框架契约（除记偏差的最小改动）。
- 不做 VCS / 商业工具验证；不做 C 侧随机与 C 侧覆盖率。
- 不把 DUT 放进 framework；`build/`、`.tools/`、各 `results/` 不入库。

---

## 7. 风险与对策

| # | 风险 | 对策 |
|---|---|---|
| R1 | `fork ... join_none` + mailbox 在 Verilator 下的行为（含 `drive_item` 立即返回后 base 调 `item_done`） | 任务 4 开头先做最小 spike；不通则退回"五通道各一个 agent"（并发由多 agent 天然提供，不需要 fork） |
| R2 | 乱序使 scoreboard 无法预测服务顺序与满空时序 | 严格数据比对只在安全流量（并发 case 的分阶段）里做；满/空/错误/flush 走串行定向 case（每事务等响应后再发下一个） |
| R3 | AXI 突发与 scoreboard 期望错位（`wlast`/`rlast` 与 `len` 不一致） | monitor 按 AW/AR 记 `len`、按 W/R 逐拍重组，提交时断言拍数 = `len+1`；展开规则写进 `design/README.md` |
| R4 | 双通道共享 FIFO 状态语义含糊（flush 与 AXI 写同拍、STATUS 快照） | 语义写进 `design/README.md`：flush 优先、STATUS 为读时快照；scoreboard 与 golden 都照它实现 |
| R5 | `cp_ooo` / `cp_outstanding` bin 命中不稳定 | 实现时确认；若难命中调随机权重或仲裁初值，不为命中改 DUT 语义 |
| R6 | toggle 覆盖天然偏低（未用地址位、未用 `wstrb` 位、AXI 固定信号） | 阈值按实测填写并写明原因，不为 PASS 改设计 |
| R7 | formal 写法受限（无 bind、无 `$past`、property 只允许 input 端口、位宽一致）且并发下 depth 可能不足 | immediate assert/cover + 手写 `prev_*`；白盒靠 `expose`；性质限制为局部不变式，depth 不够再调 |
| R8 | C bridge 多拍时序 | 桥每拍只 poll 一次，`wait_tick()` 恰好一拍；`c_write32`/`c_read32` 内跨两拍完成 APB setup/access |
| R9 | 范围大（双通道 + 突发 + 并发） | DUT 限定"APB 配置寄存器 + AXI4 从口 FIFO + 顶层"，任务 8 个，case 固定 12 个；超范围需求记入"不做" |
| R10 | SV scoreboard 与 C golden 两套模型漂移 | 寄存器映射与语义表只写在 `design/README.md`；用一条 dir case 的人工期望值交叉核对一次 |
| R11 | 新仓库 `dv sync` 需要网络拉 UVM 源码 | 离线时复用 `examples/minimal/.tools/verilator-uvm`（sha256 校验一致）；`.tools/` 不入库 |
| R12 | 与 S3c 边界混淆 | 自写 agent；复用指南写明替换点，不提前做 VIP |

---

## 8. 已确认 / 待确认

已确认（用户）：AXI4 要 **outstanding + 多 ID + 乱序**；配置通道用 **APB3**。

待确认（实施中遇到再提，不阻塞）：

- C1 读 beat 级交织：不做（建议）？
- C2 写响应乱序：不做（建议，理由见 T4）？
- C3 签核目标 0 waiver（建议）？
- C4 负向 testpoint 定 P2 且不进 testlist（建议）？
- C5 `docs/reuse_guide.md`（建议要）？

---

## 9. as-built（2026-12-10）

### 交付

`examples/ref_subsystem/`（dut `refsub`）：3 个 RTL + filelist + 语义表；tb（2 个 if、wrapper、top、sva_bind、2 个 config、`refsub_pkg.sv`）；
11 个 case（dir 5 / rand 2 / c 1 / formal 3，其中 `refsub_tp02_04_dir_01` 是负向）；C 侧 common + golden + selftest；
`testplan`（F1–F4，11 个 testpoint）、`regress/testlists/refsub_smoke.yaml`（11 job）、`coverage/refsub.yaml`、`signoff/refsub.yaml`、`formal/refsub.yaml`；
`examples/ref_subsystem/README.md` 与 `docs/reuse_guide.md`。
计划里写的"case 固定 12 个"实际是 11 个（负向 case 也算在内）。

### 验收

| # | 结果 |
|---|---|
| A1 | OK：`dv sync` 成功，`dv.lock` 记录 uvm（tarball url）与 design（local） |
| A2 | OK：`dv lint filelist` / `dv lint` / `dv testplan check` 全通过 |
| A3 | OK：`cfg_default` 与 `cfg_narrow` 都能 build+run；`cfg_narrow` 的 `-GDEPTH=4` 生效（sim.log 里 `refsub_top: … DEPTH=4 …`，case PASS） |
| A4 | OK：dir / rand / c 单独 `dv run` 全 PASS；负向 `refsub_tp02_04_dir_01` FAIL、退出码 1 |
| A5 | OK：所有 PASS 的 run 都带 `--assert`，SVA 零触发（触发即终止、不会有 `DV_RESULT` 行） |
| A6 | OK：`cg_refsub_tp02_03.cp_outstanding` 1/1、`cp_ooo` 1/1 |
| A7 | OK：`dv regress -l regress/testlists/refsub_smoke.yaml --cov` 11/11 `verdict=ok` |
| A8 | OK：`dv coverage` PASS，line 100.0 / toggle 68.7 / branch 98.15 / expr 95.28，functional 28/28，gaps 0、unregistered 0 |
| A9 | OK：`dv formal --config cfg_default` 3/3 ok（两条 `bounded_pass` + 一条 `expect: cex`） |
| A10 | OK：`dv gate` PASS（regress / coverage / formal / review），waivers used 0、warnings 0 |
| A11 | OK：框架改动一处（`Backend.seed_args()`）+ 2 条新单测，全量 254 条单测 OK |
| A12 | OK：`docs/reuse_guide.md` 给出换 DUT 的文件清单、双通道搭法、并发总线做法、VIP 替换点 |
| A13 | OK：`examples/async_fifo_formal/` 保持未跟踪、未修改 |
| A14 | 本节 |

### 与计划的偏差

1. **框架改动（计划写"框架改动为零"）**：`Backend` 新增 `seed_args(seed)`（基类 `NotImplementedError`；Verilator `+verilator+seed+{seed or 1}`、
   VCS `+ntb_random_seed={seed or 1}`），`flow/run.py:simulate()` 在 plusargs 之后追加。原因：框架只把 seed 交给 `dvstack_base_test` 重播种，
   用户代码里的 `$urandom` 不随 `--seed` 变化（Verilator 默认 `m_randSeed = 1`），不同 seed 的 coverage.dat 完全相同。
   `+verilator+seed+0` 会让 Verilator 随机取种子而不可复现，所以 0 兜成 1。单测：`tests/test_flow_run.py` 两条
   （`test_simulator_seed_reaches_sim` / `test_seed_args_never_zero`），`tests/test_regress_runner.py` 的 `FakeBackend` 补实现。
2. **DUT 实现期修的 RTL 问题**：AR 与 R 末拍同拍且同 ID 时，`rq_cnt` 会被两个更新互相抵消；改为按 ID 分别更新（同 ID 才抵消）。
3. **driver 改为 back-to-back**：AW / AR 线程握手后用 `try_get` 下一拍接着发下一笔，`gen_batch` 把**末笔**固定成单拍。
   否则并发 case 的读事务总是按 AR 顺序完成，`cp_ooo` / `cp_outstanding` 命不中。
4. **`align_flush` 分支先撤 `arvalid` 再等 flush**：等 flush 期间 `arvalid` 保持会让 DUT 把同一笔 AR 重复接受，
   同时 `a_arvalid_hold` 断言失败（`refsub_tp02_01_dir_01` 曾因此 CRASH）。
5. **formal 深度与初始状态**：三条性质都加 `m_reset_first`（formal 不给初始状态，DUT 触发器可从任意值起步）。
   AXI 性质（04.02）depth 20 在 z3 上 step 11 之后每步数分钟、撞 600s 超时，改为 depth 10（129s，仍覆盖 AW→W→B 顺序与 `arlen` 拍数）。
   另做过两次变异检查（把 `a_bid_aw_order` / `a_rlast_count` 故意改错）确认断言非空真——两条都在 1s 内报出反例。
6. **新增两个配置文件**：`coverage/refsub.yaml`（阈值按实测：line 90 / toggle 65 / branch 80 / expr 70 / functional 100；
   toggle 实测 68.7%，结构性偏低：未用地址位、`wstrb` 部分位、AXI 固定信号）与 `signoff/refsub.yaml`（`tier: smoke`、零 waiver）。
7. **C golden 头文件**：`c_cases/refsub/common/refsub_golden.h` 声明两个 DPI 可见函数，与 `refsub_regs.h` 分开。

### 数字

| 项 | 值 |
|---|---|
| smoke 回归 | 11 job / 11 ok |
| coverage | line 100.0% / toggle 68.7% / branch 98.15% / expr 95.28%；functional 28/28 = 100%；gaps 0、unregistered 0 |
| formal | 3 case：04.01 `bounded_pass` 3.2s（depth 20）、04.02 `bounded_pass` 132s（depth 10）、04.03 `cex` 0.8s |
| gate | PASS，waivers 0 / warnings 0 |
| 单测 | 254 条 OK |
