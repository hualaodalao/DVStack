# SoC 级复用指南

SoC 层的验证形态：**激励全部来自软件**，DUT 的每条通路只做被动观测，一条联合检查器把配置、存储端口、
DMA 描述符链与中断线串起来判一致性。规范条目见 `docs/framework_spec.md` §19，可运行例子是 `examples/soc_minimal`（dut `socdemo`）。

```text
        ┌──────────────────── DUT ────────────────────┐
 C 线程 ─┤ 配置口（寄存器 + 存储窗口）                  │
 (MMIO)  │   cpu 端口 ──┐                              │
         │              ├── 存储 ──┐                   │
         │   DMA ───────┘          │                   │
         │   描述符链 DMA ─────────┘   irq ────────────┤
        └──────────────────────────────────────────────┘
             ↑ 被动观测：配置口 monitor / 两个存储端口 monitor / IRQ monitor
                              ↓ 统一成一种观测事务
                        联合检查器（act-only）
```

---

## 1. 三条基本约定

| 约定 | 做法 | 为什么 |
|---|---|---|
| 软件侧不引入 CPU 模型 | 软件 = 自检查 C 测试，经 `dvstack_c_bridge_base` 的 `c_write32` / `c_read32` 访问 MMIO | 真实核 + lockstep 依赖外部工具链，超出框架边界 |
| 中断用轮询 | C 侧轮询 `STATUS` / `IRQ_PEND`，SV 侧 IRQ monitor 只计数比对 | 平台 API 没有事件通道；轮询写法在硅后行为不变 |
| 全部被动观测 | `cfg.is_active = 0`；配置口用 `vip.apb` 的 passive agent，其余通路用 tb 自写观测 agent | 激励只有一个来源（软件），观测才能与激励解耦 |

观测点一律走 **DUT 顶层输出端口**，不用 bind / 层次引用（Verilator 友好，也便于换实现）。

---

## 2. 观测 agent 怎么写

骨架约束（`uvm_lib/README.md`）：观测 agent 必须继承 `dvstack_agent_base #(T,T)`——`dvstack_monitor_base #(T)` 的
`build_phase` 会把父组件 `$cast` 成 `dvstack_agent_base #(T,T)`；agent 必须在 `dvstack_base_env::create_components()` 里创建
（父必须是 env 且 `cfg != null`，否则 fatal）。

```systemverilog
class socdemo_mem_monitor extends dvstack_monitor_base #(socdemo_obs);
  virtual socdemo_mem_if vif;
  bit master;                       // 由所在端口决定

  virtual task observe(output socdemo_obs t);
    t = null;
    @(posedge vif.clk);
    if (vif.valid === 1'b1 && vif.ready === 1'b1) begin
      t        = socdemo_obs::type_id::create("t");
      t.kind   = socdemo_obs::OBS_MEM;
      t.master = master;
      t.write  = vif.we;
      t.addr   = {22'b0, vif.addr};
      t.wdata  = vif.wdata;
      t.rdata  = vif.rdata;
      t.t      = $realtime;
    end
  endtask                          // t 保持 null 表示这一拍不发布
endclass
```

多种观测统一成一种事务（`kind` 字段），进同一个 `act_imp`，联合检查器才能跨通路判一致性；
VIP 事务经 `dvstack_vip_adapter #(VIP_TXN, DV_TXN)` 转成同一个类型。

agent 只覆盖 `create_monitor()`，把 vif 与端口身份传下去：

```systemverilog
class socdemo_mem_agent extends dvstack_agent_base #(socdemo_obs, socdemo_obs);
  virtual socdemo_mem_if vif;
  bit                  master;

  virtual function dvstack_monitor_base #(socdemo_obs) create_monitor();
    socdemo_mem_monitor m = socdemo_mem_monitor::type_id::create("mem_mon", this);
    m.vif    = vif;
    m.master = master;
    return m;
  endfunction
endclass
```

连接写在 env 的 `connect_extra()`（VIP 的 driver / monitor 在 agent 自己的 `build_phase` 才创建）：

```systemverilog
apb_agt.mon.ap.connect(apb_adp.analysis_export);
apb_adp.ap.connect(chk.act_imp);
mem_cpu_agt.mon.ap.connect(chk.act_imp);
mem_dma_agt.mon.ap.connect(chk.act_imp);
irq_agt.mon.ap.connect(chk.act_imp);
```

---

## 3. 联合检查器：`dvstack_checker_base`

`dvstack_scoreboard_base` 是 in-order 期望队列，被动观测没有序列写期望（`exp_q` 空 → `NO_EXP` mismatch），所以 SoC 层用
act-only 的 `dvstack_checker_base #(T)`：收到一笔就调 `check(t)`，返回 0 则计入 `dvstack_metrics` 并报 `uvm_error`。

```systemverilog
class socdemo_joint_checker extends dvstack_checker_base #(socdemo_obs);
  virtual function bit check(socdemo_obs t);   // 期望全部由观测推演
    case (t.kind)
      socdemo_obs::OBS_APB: return check_apb(t);
      socdemo_obs::OBS_MEM: return check_mem(t);
      default:              return check_irq(t);
    endcase
  endfunction
endclass
```

期望来源：影子寄存器 + 影子存储 + 描述符链状态机 + IRQ 计数。两条实现要点：

- **模型始终跟随 DUT 推进**：一笔观测报错后不要提前返回而丢掉状态更新，否则模型与 DUT 脱同步，
  后面每一笔都会级联报错。做法是"记录首个失败原因 + 继续按 DUT 实际行为更新影子"。
- **收尾一致性由 case 调**：tb 侧不得覆盖 `report_phase`（`dv lint` 禁止），所以检查器提供一个
  `final_check()`，case 在 C 线程回报 `c_status` 之后调用（中断计数、描述符链必须空闲）。

```systemverilog
virtual task run_test_sequence(uvm_phase phase);
  while (dvstack_metrics::c_status == dvstack_metrics::C_STATUS_NONE) @(posedge denv.cr_vif.clk);
  repeat (4) @(posedge denv.cr_vif.clk);   // 留几拍让最后一拍的观测进检查器
  denv.chk.final_check();
endtask
```

---

## 4. 描述符链怎么判

检查器从配置口观测 `DESC_ADDR` 与 `CTRL.start`，从存储端口观测 DMA 的取指与搬运，按影子内存里的 `next` 推演整条链：

| 观测 | 推演 |
|---|---|
| `CTRL` 写 `start=1` 且链空闲 | 记录描述符地址，进入取指 |
| 取指 4 个字 | `src` / `dst` / `len` / `next`；`len == 0` → 期望 `err`、链结束 |
| 搬运读 | 期望地址 = `src[11:2] + cnt`，数据进暂存 |
| 搬运写 | 期望地址 = `dst[11:2] + cnt`、数据 = 暂存；`cnt + 1 == len` 时看 `next` |
| `next == 0` | 期望一次 `done`，`irq_en = 1` 时期望一次中断；链回空闲 |
| `next != 0` | 下一级描述符地址 = `next[11:2]`，回到取指 |

示例 DUT 把时序顺序化（取指 → 搬运 → 下一级，不做取指预取），所以推演与实际一一对应。带预取的实现需要把"取指完成"与"搬运中"两个状态分开建模。

---

## 5. 多主一致性怎么判

两个主端口写同一块存储时，用**单一影子 + 各自的写记录**：

- 观测到的写按到达顺序应用到影子，读按影子比对；
- 同一个字被两个主端口都写过 = 写冲突，直接判 mismatch；
- case 只发不冲突的流量，精确期望留给不重叠的场景（与并发总线的"安全流量"同构）。

为了让"同一拍两个端口同时完成握手"不产生观测歧义，示例 DUT 的仲裁保证一拍最多一个端口完成握手（`dma_ready = !cpu_valid`）。
两个端口各自保序即可，不需要跨端口排序。

活状态（`busy` / `done` / `err` / `pend`）用**延后可见**：事件发生时刻 T 的变更只对时刻严格大于 T 的观测可见，
避免同拍采样歧义。

---

## 6. 驱动复用与硅后

寄存器偏移、描述符填充、状态轮询写一次放在 `c_cases/_shared/`（约定见 `docs/c_case_guide.md` §2.1），
各 dut 的 `selftest/<case>/` 只写自己的激励与自检。上 FPGA / 硅后只替换平台层实现，C 测试源码不动。

---

## 7. 五分钟跑通（`examples/soc_minimal`）

```bash
cd examples/soc_minimal
../../.venv/bin/dv sync
../../.venv/bin/dv lint && ../../.venv/bin/dv lint filelist && ../../.venv/bin/dv testplan check
../../.venv/bin/dv run -t socdemo_tp01_01_c_01     # 描述符链
../../.venv/bin/dv run -t socdemo_tp01_02_c_01     # 中断
../../.venv/bin/dv run -t socdemo_tp02_01_c_01     # 多主一致性
../../.venv/bin/dv run -t socdemo_tp02_02_c_01     # 负向：期望 FAIL、退出码 1
../../.venv/bin/dv regress                        # smoke 3 job
```

---

## 8. 限制与排查

- 不做 CPU / ISA 模型、不做 lockstep；不做 AXI4 SoC 通道；不做 SoC 级 formal / coverage / gate 数字。
- 不做多 dut 仓库：`[[design]]` 与 `ral/` 都是仓库级全局编译，多 dut 会让每个 dut 的 build 带上别人的 RTL / 模型。
- 观测 agent 的参数必须是 `#(T,T)`，且必须在 env 的 `create_components()` 里创建，否则 build_phase fatal。
- 等待一律用 `@(posedge/negedge clk)` 轮询；`wait(<带函数调用的表达式>)` 在本机 Verilator 上会卡在当前时刻。
- 一笔观测报出多条错误且错误内容互不相关 → 检查器在报错后提前返回、模型脱同步（见 §3）。
- 中断计数对不上 → 确认 C 侧是轮询而不是"阻塞等中断"，并确认 W1C 清中断的写被观测到。
