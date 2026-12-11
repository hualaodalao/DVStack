# refsub design 语义表

行为级参考 subsystem：APB3 配置通道 + AXI4 数据通道（同步 FIFO）。
本文件是 SV scoreboard 与 C golden 的唯一真源，两边都照这里的语义实现。

## 参数

| 参数 | 默认 | 含义 |
|---|---|---|
| `AW` | 8 | APB 地址位宽 |
| `DW` | 32 | 数据位宽 |
| `DEPTH` | 8 | FIFO 深度（2 的幂） |
| `MAX_LEN` | 8 | 允许的最大突发拍数（`len` 上限） |
| `IDW` | 2 | AXI ID 位宽（4 个 ID） |
| `MAX_OUT` | 4 | 每通道最大在途事务数 |
| `AXAW` | 8 | AXI 地址位宽 |

## APB3 配置通道

零等待：`PREADY` 常 1。setup 相（`PSEL=1, PENABLE=0`）→ access 相（`PENABLE=1`）。
写数据在 access 相采样；`PRDATA` / `PSLVERR` 只在 access 相有效，其余时间 `PSLVERR=0`。

| 偏移 | 名称 | 访问 | 语义 |
|---|---|---|---|
| 0x00 | ID | RO | 常量 `0x5245_4653` |
| 0x04 | SCRATCH | RW | 复位 0 |
| 0x08 | STATUS | RO | bit0 empty、bit1 full、bit[15:8] count（读时快照） |
| 0x0C | CTRL | RW | bit0 写 1 触发 flush；读回 flush 当前值（自清零） |
| 0x10 | MAX_LEN | RO | 常量 `MAX_LEN` |

错误：未映射地址（含未对齐地址）读写都 `PSLVERR=1`、读回 0；只读寄存器被写时写入忽略且 `PSLVERR=1`。

flush 是寄存器输出：CTRL 写入的**下一拍**拉高一个周期。

## AXI4 数据通道

数据窗口：地址必须落在 `0x00..0x0F` 且 4 字节对齐；地址本身不参与寻址（FIFO 只有一个数据口）。

### 写通道

- `awready = (写队列占用 < MAX_OUT)`；`aw` 握手按接受顺序入**全局写队列**。
- `wready = (存在已接受但数据未收完的写事务)`，因此 W 至少滞后 AW 一拍；W beat 按 AW 顺序归属队首事务。
- 事务数据收齐（`wlast` 或 beat 数达到 `len+1`）后标记完成。
- B 通道按 **AW 接受顺序** 发响应：`bid` = 队首 `awid`，`bvalid` 保持到 `bready`，`bresp` 在 `bvalid` 期间稳定。
- 写响应不做乱序：AXI4 规定 W 数据顺序等于 AW 顺序，写完成顺序因此固定。

### 读通道

- `arready = (读在途事务数 < MAX_OUT)`；`ar` 握手按 `arid` 入 **per-ID 队列**。
- R 通道用**跨 ID 轮询仲裁**：从 `rr_ptr` 开始找第一个有在途读事务的 ID，选中后连续发完该事务全部 beat
  （不做 beat 级交织），`rr_ptr` 指向被选中 ID 的下一个。
- 同一 ID 的读事务按 AR 接受顺序完成；不同 ID 之间可以乱序完成；多个读事务可同时在途。
- `rvalid` 保持到 `rready`，`rdata` / `rresp` 在 `rvalid` 期间稳定，最后一拍 `rlast=1`，`rid` = 该事务 ID。
- beat 数据从 FIFO 队首出队，**出队顺序 = 服务顺序**（与 AR 顺序可以不同）。

### 错误与边界

| 情形 | 写 | 读 |
|---|---|---|
| `len > MAX_LEN`、`size != 2`、`burst != INCR`、地址越界或未对齐 | 事务不执行，数据 beat 仍被接受，`bresp = SLVERR` | 事务不执行，每拍 `rdata = 0`、`rresp = SLVERR`，FIFO 不出队 |
| `wstrb` 非全 1 | 该 beat 不入队，事务 `bresp = SLVERR` | — |
| FIFO 满 | 该 beat 丢弃，事务 `bresp = SLVERR` | — |
| FIFO 空 | — | 该 beat `rdata = 0`、`rresp = SLVERR`，FIFO 不出队 |
| flush 当拍 | 该 beat 丢弃，事务 `bresp = SLVERR` | 该 beat `rdata = 0`、`rresp = SLVERR`，FIFO 不出队 |

flush 当拍 FIFO 指针清零；flush 之外读写 beat 互不影响，同时 push + pop 时计数不变。

## 建模要点

- scoreboard 写侧按 AW 顺序维护事务队列，校验 W beat 归属、`bid` 顺序与 `bresp`。
- scoreboard 读侧按 ID 维护在途事务队列（校验 `rid` / `rlast` / 拍数），数据用**单一 expected FIFO**
  按 R beat 到达顺序消费（因为出队顺序 = 服务顺序）。
- 满/空/错误/flush 的精确期望只在**串行**（每事务等响应后再发下一个）场景下可预测；
  并发场景只发"安全流量"：写入量 ≤ `DEPTH`、读 beat 总量 ≤ 已完成写入量、不发非法参数、不在 flush 期间发 AXI 事务。
- C golden 只覆盖 APB 配置寄存器语义（ID / SCRATCH / CTRL / 未映射地址），不涉及 FIFO 数据。
