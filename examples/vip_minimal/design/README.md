# vipdemo 设计

演示 DvStack 协议 VIP 接入用的最小 DUT：一条 APB3 配置通道、一个 AXI4 从口 RAM、一个 AXI4 主口 copy engine。
三个端口各接一个 VIP：APB master 配寄存器，AXI master 读写内部 RAM，AXI slave 当外部内存。

## 寄存器（APB3，零等待，地址 8 位）

| 偏移 | 名称 | 属性 | 说明 |
|---|---|---|---|
| 0x00 | ID | RO | 固定 `0x5649_5044`；写回 PSLVERR |
| 0x04 | SCRATCH | RW | 读写测试用 |
| 0x08 | SRC | RW | copy engine 源地址 |
| 0x0C | DST | RW | copy engine 目的地址 |
| 0x10 | LEN | RW | copy 的字数（1..256） |
| 0x14 | CTRL | WO | bit0 写 1 启动 copy，自清，读回 0 |
| 0x18 | STATUS | RO | bit0 busy，bit1 done；写回 PSLVERR |

未对齐（`paddr[1:0] != 0`）、`paddr > 0x18`、只读寄存器写 → `PSLVERR`，且不改寄存器。

## AXI4 从口（内部 RAM）

- 4096 字 RAM，地址范围 `0x0000_0000 .. 0x0000_3FFF`，字对齐访问（size=2）。
- AW / W / AR 各 4 深请求队列，支持多笔 outstanding；响应按接受顺序发出，因此每 ID 天然保序。
- 支持 INCR / FIXED；WRAP 与越界地址回 `SLVERR` 且不改内存。
- `WSTRB` 按字节写。

## AXI4 主口（copy engine）

- 单 ID（id=0）、INCR、size=2；一次 AR 突发读满内部缓冲，再一次 AW + W 突发写出，最后等 B。
- `LEN == 0` 或 `LEN > 256` 时不发起任何访问，直接置 done。
- 源与目的都在 AXI slave VIP 的内存里，测试用 backdoor 预置与校验。
