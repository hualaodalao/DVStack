# socdemo design 语义表

SoC 级最小示例：APB3 从口（寄存器 + SRAM 窗口）+ 双端口 SRAM（CPU 窗口 / DMA，cpu 固定优先）+
描述符链 DMA + 中断输出。激励全部来自软件（C 测试经桥访问 MMIO），每条通路只做被动观测。
本文件是 SV 联合检查器与 C 驱动的唯一真源，两边都照这里的语义实现。

## 参数

| 参数 | 默认 | 含义 |
|---|---|---|
| `WORDS` | 1024 | SRAM 字数（4 KiB），字索引 = 字节偏移 `[11:2]` |
| 地址位宽 | 32 | APB 地址与数据都是 32 位 |

## APB3 从口

零等待：`PREADY` 常 1。setup 相（`PSEL=1, PENABLE=0`）→ access 相（`PENABLE=1`）。
写数据在 access 相采样；`PRDATA` / `PSLVERR` 只在 access 相有效，其余时间为 0。

| 偏移 | 名称 | 访问 | 语义 |
|---|---|---|---|
| 0x00 | ID | RO | 常量 `0x534F_4344` |
| 0x04 | SCRATCH | RW | 复位 0 |
| 0x08 | DESC_ADDR | RW | 首个描述符的 SRAM 字节偏移 |
| 0x0C | CTRL | RW | bit0 start（自清，读回 0）、bit1 irq_en |
| 0x10 | IRQ_PEND | RW1C | bit0 DMA 完成中断挂起；写 1 清 |
| 0x14 | STATUS | RO | bit0 busy、bit1 done、bit2 err |
| 0x1000–0x1FFC | SRAM 窗口 | RW | 字索引 = `paddr[11:2]` |

错误：未映射地址、未对齐地址读写都 `PSLVERR=1`、读回 0；只读寄存器（ID / STATUS）被写时写入忽略且 `PSLVERR=1`。

- `start` 只在 DMA 空闲（`busy=0`）时生效；busy 期间的 start 写被接受（不报 `PSLVERR`）但不启动。
- `start` 生效的同一拍清 `done` / `err`，让下一条链有干净的完成标志；`irq_pend` 只能靠 W1C 清。
- `done` 脉冲与 W1C 同拍时置位优先，不丢中断。

## SRAM 与仲裁

- 异步读、同步写；复位把全部字清 0。
- `cpu_ready` 常 1；`dma_ready = !cpu_valid`。cpu 端口有访问的那一拍 dma 等待。
- 因此**同一拍最多一个端口完成握手**，观测侧不会看到同拍双写。
- cpu 端口只承载 APB 窗口访问；dma 端口承载 DMA 的取指与搬运。

## 描述符链 DMA

描述符是 SRAM 里的 4 个连续字，偏移相对 `DESC_ADDR`：

| 字 | 字段 | 语义 |
|---|---|---|
| 0 | `src` | 源字节偏移 |
| 1 | `dst` | 目的字节偏移 |
| 2 | `len` | 搬运字数；`0` 视为非法描述符 |
| 3 | `next` | 下一级描述符字节偏移；`0` 表示链尾 |

时序（严格顺序，不做取指预取）：

1. `start` 后逐拍取 4 个描述符字（`ptr+0..3`）。
2. 取完才决定下一步：`len == 0` → 置 `err`、链终止、不置 `done`、不产生中断。
3. 否则按 `src + 4*i` 读一个字，紧接一拍写 `dst + 4*i`，`i` 从 0 到 `len-1`。
4. 搬完后 `next == 0` → 置 `done`、链结束；否则 `ptr = next` 回到第 1 步。
5. 链结束时置 `irq_pend`；`irq = irq_pend & irq_en`。

地址按 `offset[11:2] + i` 计算并截断到 10 位，越界偏移按 SRAM 大小回绕。

## 观测端口

| 端口 | 信号 | 说明 |
|---|---|---|
| cpu | `o_cpu_valid / ready / we / addr / wdata / rdata` | SRAM cpu 端口握手 |
| dma | `o_dma_valid / ready / we / addr / wdata / rdata` | SRAM dma 端口握手 |
| irq | `irq` | 中断线，电平 = `irq_pend & irq_en` |

## 联合检查约定

- 影子 SRAM 按观测顺序应用写、比对读；两个端口同一拍最多一笔，所以顺序无歧义。
- **写冲突**：同一个字被 cpu 端口与 dma 端口都写过 → 判冲突（示例 case 只发不冲突流量，
  负向 case 故意制造冲突）。窗口取整次仿真：两次写谁先谁后都算冲突。
- `STATUS` / `IRQ_PEND` 是活状态：DMA 事件与 W1C 在发生后的**下一拍**才对外可见，
  检查器按"事件时刻严格早于观测时刻"推演，避免同拍采样歧义。
- 中断次数：每次链正常结束且 `irq_en=1` 期望一次 `irq` 上升沿；收尾时观测次数必须等于期望次数。
- 已知边界：`start` 与上一条链的 `done` 脉冲同拍时 `done` 标志的归属不在检查范围
  （C 驱动总是先等 `done` 再发下一次 `start`）。
