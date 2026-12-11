# soc_minimal —— SoC 级复用示例

激励全部来自软件：DUT 的每条通路只做被动观测，一条联合检查器把 APB 配置、两个 SRAM 端口、
DMA 描述符链与中断线串起来判一致性。软件驱动写一次放在 `c_cases/_shared/`，换平台层即可上 FPGA / 硅后。

语义真源是 [`design/README.md`](design/README.md)：寄存器表、描述符布局、SRAM 仲裁、DMA 时序与联合检查约定都在那里。

```
        ┌──────────────────── socdemo_top_dut ────────────────────┐
 C 线程 ─┤ APB3 从口（寄存器 + SRAM 窗口）                         │
 (MMIO)  │   cpu 端口 ──┐                                          │
         │              ├── 1024 字 SRAM ──┐                       │
         │   DMA ───────┘                  │                       │
         │   描述符链 DMA ─────────────────┘   irq ────────────────┤
        └──────────────────────────────────────────────────────────┘
             ↑ 被动观测：APB monitor / 两个 SRAM 端口 monitor / IRQ monitor
                              ↓ 统一成 socdemo_obs
                        socdemo_joint_checker（act-only）
```

## 五分钟跑通

```bash
cd examples/soc_minimal
../../.venv/bin/dv sync                 # 拉 UVM（离线时复用 examples/ref_subsystem/.tools）
../../.venv/bin/dv lint && ../../.venv/bin/dv lint filelist
../../.venv/bin/dv testplan check
../../.venv/bin/dv run -t socdemo_tp01_01_c_01
../../.venv/bin/dv regress              # socdemo_smoke：3 个 job
```

负向 case 不进 testlist，单独看退出码：

```bash
../../.venv/bin/dv run -t socdemo_tp02_02_c_01   # 期望 FAIL、退出码 1
```

## case 一览

| case | tp | 讲什么 |
|---|---|---|
| `socdemo_tp01_01_c_01` | 01.01 | 两级描述符链：start → 逐级搬运 → 链尾 done，目的区读回与源图样一致 |
| `socdemo_tp01_02_c_01` | 01.02 | 中断路径：`irq_en=1` → C 侧轮询 `IRQ_PEND` → W1C 清中断 → `irq` 拉低 |
| `socdemo_tp02_01_c_01` | 02.01 | 多主一致性：DMA 搬运期间 CPU 写不重叠区域，末尾两块全量读回 |
| `socdemo_tp02_02_c_01` | 02.02 | 负向：CPU 与 DMA 写同一批字 → 联合检查器报写冲突 → FAIL |

每个 case 的 SV 侧只有 `create_cfg` / `set_config`（`is_active = 0`）/ `build_env` / `run_test_sequence`
（等 C 线程回报 `c_status`，再调 `chk.final_check()`）；激励与自检都在 C 侧。

## 三条约定

- **中断用轮询**：C 侧轮询 `STATUS` / `IRQ_PEND`，SV 侧 IRQ monitor 只做计数比对。同一份 C 代码在硅后行为不变。
- **被动观测走顶层端口**：两个 SRAM 端口的握手信号与 `irq` 都是 DUT 顶层输出，不用 bind / 层次引用。
- **影子按观测顺序应用**：单一 SRAM 影子 + 两个端口各自的写记录；同一个字被两个端口都写过即判写冲突。

## 目录

```
design/            # APB3 从口 + 双端口 SRAM + 描述符链 DMA + filelist + 语义表
tb/socdemo/        # if / wrapper / top / env(socdemo_pkg.sv) / configs
tests/socdemo/c/   # 4 个 case 的 SV 壳
c_cases/_shared/   # 跨 dut 复用的驱动（寄存器偏移、描述符填充、轮询）
c_cases/socdemo/   # selftest：每个 case 一个入口 <case>_main
testplan/ regress/
```

## as-built 结果

| 项 | 结果 |
|---|---|
| smoke 回归 | 3 job（`socdemo_smoke.yaml`）全部 `verdict=ok` |
| `tp01_01`（描述符链） | compared 117 / mismatches 0 / `c_status=1` |
| `tp01_02`（中断） | compared 73 / mismatches 0 / `irq_seen=1 irq_exp=1` |
| `tp02_01`（多主一致性） | compared 175 / mismatches 0 |
| `tp02_02`（负向） | compared 84 / mismatches 8（8 个字各一次写冲突），退出码 1 |
