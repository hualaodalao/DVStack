# S11 SoC 级复用集成 实施计划

状态：**已批准，已实施**（as-built 见 §8）。
依赖 S10 / S5 已完成；S3c 已提交（`e86d7c3`）。
主计划条目：`plan-verification-framework.md` 的 `### S11 SoC 级复用集成`
（目标：被动 agent + 软件驱动场景；任务：① SoC env 模板（被动 monitor + 自检查 C 双轨）② 中断/DMA 描述符链/多主一致性场景
③ 软件驱动 harness 复用 ④ SoC testplan + 联合 scoreboard；验收边界：SoC 模板跑一个自检查 C 场景（中断/DMA）+ 被动 monitor 联合检查）。

---

## 0. 关键取舍

| # | 取舍 | 决定 | 说明 |
|---|---|---|---|
| T1 | 软件侧形态 | **不引入 CPU 模型**；软件 = 自检查 C 测试，经 `dvstack_c_bridge_base` 的 `c_write32` / `c_read32` 访问 MMIO | 真实核 + riscv-dv / Spike lockstep 依赖外部工具链，超出框架边界；主计划技术要点只作"可接"说明 |
| T2 | 中断建模 | **C 侧轮询状态寄存器**（`STATUS` / `IRQ_PEND`）+ SV 侧被动 IRQ monitor 联合检查；不用"SV 读 hook 阻塞等中断" | 机制上后者可行（`post()` 阻塞到 `done()`，SV hook 可消耗仿真时间），但同一份 C 代码在硅后行为会不同；轮询可原样上 FPGA / 硅后 |
| T3 | 观测通路 | SoC 层**全部被动**（`cfg.is_active = 0`）：APB 用 `vip.apb` 的 passive agent；SRAM 端口与中断线用 tb 自写 `dvstack_agent_base` + `dvstack_monitor_base` | `apb_agent.active = 0` 时只建 monitor；自写观测 agent 走骨架约束（父必须是 env、agent 参数必须是 `#(T,T)`） |
| T4 | 联合检查 | **新增 `dvstack_checker_base #(T)`**（act-only，无期望队列；hook `check(T)` / `item_str(T)`；计入 `dvstack_metrics`） | `dvstack_scoreboard_base` 是 in-order 期望队列，被动观测没有序列写期望（`exp_q` 空 → `NO_EXP` mismatch）。备选：tb 侧自写 `uvm_subscriber`（不违反硬约束 1，但骨架里没有对应基类）——列为偏差项，由用户裁决 |
| T5 | 观测事务 | 三种观测（APB / SRAM 端口 / IRQ）统一成 `socdemo_obs`（`kind` 字段），单个 `act_imp` 做联合检查；APB 经 `dvstack_vip_adapter #(apb_txn, socdemo_obs)` 转换 | 一个 checker 同时持有寄存器影子 + SRAM 影子 + 描述符链状态 + IRQ 计数，才能做跨通路一致性判断 |
| T6 | DUT 范围 | `socdemo` = APB3 从口（寄存器 + SRAM 窗口）+ 双主端口 SRAM（CPU 窗口 / DMA，固定优先级）+ 描述符链 DMA + 中断输出；观测点走**顶层输出端口** | 不用 bind / 层次引用（Verilator 友好）；不做 AXI4（并发 / 乱序已在 S10 覆盖） |
| T7 | 多主一致性 | checker 维护单一 SRAM 影子，按**观测顺序**应用写、比对读；另加"同一字在重叠窗口内被两个主端口写 = 冲突 mismatch"；case 只发不冲突流量 | 与 S10 并发 case 的"安全流量"同构：精确期望留给不冲突场景 |
| T8 | 描述符链 | checker 从 APB 观测 `DESC_ADDR` / `CTRL.start`，从 SRAM 端口观测 DMA 取指与搬运，按影子内存里的 `next` 推演链；链尾 `next == 0` → 期望一次 `done` + 一次 IRQ（`irq_en = 1` 时） | 期望由观测推演，不靠序列登记，符合"软件驱动、被动检查" |
| T9 | C 驱动复用 | **新增 `c_cases/_shared/` 约定**（`flow/csrc.py` + `flow/lint.py`）；仅当 `c_cases/<dut>` 存在时参与编译 | 保持"没有 `c_cases/<dut>` 的 dut 完全不变"的不变量；`_shared` 下禁止 `_main` 入口（入口归属 `selftest/`） |
| T10 | 硅后复用 | 仍靠替换平台层（`docs/c_case_guide.md` §8 已有）；**不**引入 C 侧构建系统 / `dv cbuild` | 引入 C 构建系统与平台实现约定超出本 story |
| T11 | 示例位置 | `examples/soc_minimal/`（dut `socdemo`），单 dut、单 design | 不动 `examples/ref_subsystem`（保 S10 签核数字）、不动 `examples/vip_minimal` / `examples/minimal` |
| T12 | 多 dut 仓库 | **不做**（不做 `dv add-dut`、不做 `dv lint` 多 dut 汇总） | `[[design]]` 与 `ral/` 都是仓库级全局编译，多 dut 会让每个 dut 的 build 带上别人的 RTL / 模型；两级复用在示例里用"同一 dut 内复用 VIP + 自写观测 agent"表达。要双 dut 仓库另开 story |
| T13 | 框架改动 | 只加 `dvstack_checker_base` + `_shared` C 约定；不改 `dvstack_scoreboard_base` / `dvstack_c_bridge_base` / CLI / `files.f` 段序 | 与 S10「零改动优先」同思路，取最小面 |
| T14 | 不做的事 | 不做 CPU / ISA 模型、不做 riscv-dv / Spike、不做 AXI4 SoC 通道、不做 SoC 级 formal / coverage / gate 数字、不做 C 侧构建系统、不改 `tb/soc/*` 脚手架目录、不碰 `examples/async_fifo_formal/` | 保持 story 边界 |
| T15 | 验证链 | 示例：`dv sync → dv lint → dv lint filelist → dv testplan check → dv build → dv run(逐 case，含负向) → dv regress`；另跑 ref_subsystem 与 vip_minimal 确认未受影响；全量单测 | 与 S3b / S3c 一致 |

---

## 1. 目标

给出一个 SoC 层的验证形态：**激励全部来自软件**（C 测试经桥访问 MMIO），DUT 的每条通路只做被动观测，
一条联合检查器把 APB 配置、SRAM 端口、DMA 描述符链与中断线串起来判一致性；软件驱动代码在 `c_cases/_shared/`
写一次供多个 dut 的 case 复用，替换平台层即可上 FPGA / 硅后。框架侧只补两处最小缺口：act-only 检查基类、共享 C 目录。

---

## 2. 现状事实（已核实）

- **F1 C 平台 API**：`src/dvstack/hdl/c/dvstack_c_plat.h` 只有 `dv_write32` / `dv_read32` / `dv_status` + `DV_STATUS_*` + `DVSTACK_C_API`；没有事件 / 中断通道。
- **F2 平台层时序**：`dvstack_c_plat.c` 的 `post(kind, addr, data)` 持锁阻塞到 `dvstack_c_done()`，一次只有一个在途请求；文件头注释明确"SV 侧 hook 可以自由消耗仿真时间"。
- **F3 桥**：`uvm_lib/c/dvstack_c_bridge_base.sv`：`run_phase` 自己 raise objection → `wait_ready()` → `ctrl.start(entry)`（`entry = {cfg.test_id}_main`，`dvstack_metrics::is_c_case` 判 kind 段 `_c_`）→ 每拍 `wait_tick()` + `poll_once()`（只处理 kind 1 写 / 2 读）→ `finished()` 退出 → `dvstack_metrics::set_c_status()`；hook 为 `wait_ready` / `wait_tick` / `c_write32` / `c_read32`。
- **F4 判定**：`dvstack_base_test::report_phase`：`c_status == FAIL` 或 c case 未回报 PASS → FAIL（`$fatal(1)`）；`flow/run.py` 另按 case 文件位置做独立强制 FAIL。
- **F5 C 源收集**：`flow/csrc.py: c_sources(root, dut)` 只扫 `c_cases/<dut>`：sources = 排序后的 `**/*.c` + 框架 `dvstack_c_plat.c`，headers = `**/*.h`，incdirs = `common` → 各 `selftest/<case>` → 包内 `hdl/c`，cases = `selftest/` 下的目录名；目录不存在时四项全空（filelist 与命令保持不变）。`dispatch_source(cases)` 生成 `<case>_main` 分发表。
- **F6 C lint**：`flow/lint.py: lint_c_cases(root, dut)`：C1 仿真器头 / C2 `main()` / C3 `selftest/<case>` 目录名 = case 名 + `int <case>_main(` + `tests/<dut>/c/<case>.sv` 存在 / C4 `import "DPI-C"` 只允许 `tb/<dut>/**` 与 `tests/<dut>/c/**` / C5 `golden/` 未被 import → WARN / C6 DPI 可见符号需 C linkage；另有反向规则：`tests/<dut>/c/*.sv` 必须有 `selftest/<case>/<case>.c`。
- **F7 scoreboard 基类**：`uvm_lib/scoreboard/dvstack_scoreboard_base.sv`：in-order 期望队列；`write_act` 时 `exp_q` 为空 → `inc_mismatch("NO_EXP")` + `uvm_error`；`report_phase` 残留期望 → `UNMATCHED_EXP`。→ 被动观测（没有序列写期望）不能直接用它。
- **F8 agent / monitor 基类**：`dvstack_agent_base #(REQ,RSP)`：monitor 恒建，sqr / drv 仅 `cfg.is_active`；`build_phase` 要求父是 `dvstack_base_env` 且 `e.cfg != null`（否则 fatal）；`dvstack_monitor_base #(T)` 的 `build_phase` 把父 `$cast` 成 `dvstack_agent_base #(T,T)` → 自写观测 agent 必须 `#(T,T)`；`observe(output T t)` 在 active / passive 都跑，返回非 null 才 `ap.write`。
- **F9 APB VIP**：`hdl/vip/apb/dvstack_vip_apb_pkg.sv`：`apb_agent` 有 `active` 字段，`build_phase` 里恒建 `mon`、active 才建 `sqr` / `drv` → analysis port 连接必须写在 env 的 `connect_extra()`；`apb_monitor` 在 `psel && penable && pready` 的 posedge 发一笔；`dvstack_vip_apb_if` 无 modport，tb 侧桥可直接驱动。
- **F10 adapter**：`uvm_lib/vip/dvstack_vip_adapter.sv`：`extends uvm_subscriber #(VIP_TXN)`，`ap` 在 `build_phase` 建，`convert()` 返回 null 表示丢弃。
- **F11 结构 lint**：`lint_structure(root, dut, duts)` 只扫 `tb/<dut>/**` 与 `tests/<dut>/**`；`import <x>_pkg::*` 放行 `duts` / `uvm` / `dvstack` / `ral/*.sv` / 已加载组件包；禁止覆盖 phase、`run_test()`（只允许 `tb/<dut>/top/<dut>_top.sv`）、`$finish` / `$fatal` / `$value$plusargs` / `$test$plusargs`、config_db 通配。
- **F12 filelist**：`flow/filelist.py: build_filelist()` 段序 uvm → uvm_lib → component → design → ral → tb（`tb/<dut>/<dut>_tb.f`，相对路径按 filelist 所在目录改写为绝对路径）→ tests（只 `tests/<dut>/{directed,random,c}`）→ tb config defines；`lint_filelists()` 只检查 design 与 component filelist，**tb filelist 不受检**。`uvm_lib.f` 用 `+incdir+<子目录>` + `dvstack_pkg.sv`（package 内 `` `include `` 各基类）组织。
- **F13 脚手架**：`templates/project/layout.yaml` 已建 `tb/soc/{top,wrappers,configs,agents,env}` 空目录（不渲染文件），其余按 `DUTNAME` 渲染；`dv.toml` 模板 `duts = ["$dut"]`、`[components] load = []`、`[[design]]` 占位。
- **F14 testplan 契约**：`TP-<dut>-<nn>.<mm>`；case `<dut>_tp<nn>_<mm>_<kind>_<idx>`（kind ∈ dir/rand/c/formal）且必须登记（孤儿报错）；coverage `cg_<dut>_tp<nn>_<mm>[.cp]`；testlist 的 `test` / `tp` 必须登记；`dv testplan check` 扫全部 `testplan/*_testplan.yaml`。
- **F15 指标**：`uvm_lib/base/dvstack_metrics.sv`：`inc_compared()` / `inc_mismatch(id)` / `set_c_status()` / `is_c_case()`；`compared` / `mismatches` 与 UVM 错误数一起决定 PASS/FAIL。
- **F16 单测基线**：`cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"` 当前 270 项 OK；`tests/test_c_cases.py` 已覆盖 `c_sources` / `dispatch_source` / `lint_c_cases`；`tests/flowutil.py: make_repo()`。
- **F17 Verilator 约束（沿用）**：固定 `+define+UVM_NO_DPI`；virtual interface 不能与 `null` 比较；`` `uvm_analysis_imp_decl `` 必须在 package scope；注释不能以 `Verilator` 开头；`wait(<带函数调用的表达式>)` 会卡在当前时刻；`/tmp` 下跑新二进制会卡 dyld（须在项目 `build/` 下运行）。

---

## 3. 范围

**做**：`uvm_lib/checker/dvstack_checker_base.sv`（+ `uvm_lib.f` / `dvstack_pkg.sv`）；`c_cases/_shared/` 约定（csrc + lint）；
自包含示例 `examples/soc_minimal/`（dut `socdemo`：DUT + tb + C 驱动 + 4 个 case + testplan / testlist）；
`docs/soc_guide.md`；spec / c_case_guide / methodology / reuse_guide / uvm_lib README / CONTEXT / 主计划 / 本计划 as-built；单测；收敛验证。

**不做**：见 T14。

---

## 4. 任务分解

### 任务 1　`dvstack_checker_base`（`src/dvstack/hdl/uvm_lib/checker/`）

- `dvstack_checker_base.sv`：package scope `` `uvm_analysis_imp_decl(_chk) ``；`class dvstack_checker_base #(type T = uvm_sequence_item) extends uvm_scoreboard;`；
  `act_imp`（`uvm_analysis_imp_chk #(T, chk_t)`，`build_phase` 建）；入口方法名由宏后缀决定：`write_chk(T t)` →
  `dvstack_metrics::inc_compared()`，`check(t)` 为 0 则 `inc_mismatch("CHECK")` + `uvm_error`（带 `item_str(t)`）；本地计数 `n_checked` / `n_failed`；
  用户 hook：`virtual function bit check(T t)`（默认返回 1）、`virtual function string item_str(T t)`；`report_phase` 打一行 `checker: checked=<n> failed=<m>`。
- `uvm_lib.f` 加 `+incdir+checker`；`dvstack_pkg.sv` 在 scoreboard 之后 `` `include "dvstack_checker_base.sv" ``。
- 不动 `dvstack_scoreboard_base`（既有示例行为不变）。

### 任务 2　共享 C 目录（`c_cases/_shared/`）

- `flow/csrc.py`：新增 `SHARED_DIR_NAME = "_shared"`；`c_sources()` 在 `c_cases/<dut>` 存在时追加 `_shared` 下排序后的 `**/*.c`、`**/*.h`，
  incdirs 顺序定为 `common` → `_shared` 根 → `_shared` 下含 `.h` 的子目录（排序、去重）→ 各 `selftest/<case>` → 包内 `hdl/c`；
  `c_cases/<dut>` 不存在时四项仍全空。
- `flow/lint.py: lint_c_cases()`：`_shared` 纳入 C1（仿真器头）/ C2（`main()`）/ C6（DPI 可见符号 C linkage）；新增 **C7**：`_shared` 下不得定义 `_main` 入口
  （`\bint\s+\w+_main\s*\(`），入口只能在 `selftest/`；`_shared` 不参与 C3 / C5。
- 现有 `c_cases/<dut>` 的行为与文案不变。

### 任务 3　示例 DUT（`examples/soc_minimal/design/`）

- `rtl/socdemo_sram.sv`：1024 字 SRAM；两个访问端口（cpu / dma），固定优先级（cpu 优先，dma 等待）；`valid / ready / we / addr / wdata / rdata`。
- `rtl/socdemo_regs.sv`：APB3 从口（零等待）：`0x00 ID`（RO `0x534F_4344`）、`0x04 SCRATCH`（RW）、`0x08 DESC_ADDR`（RW）、`0x0C CTRL`（bit0 start 自清、bit1 irq_en）、
  `0x10 IRQ_PEND`（W1C）、`0x14 STATUS`（bit0 busy、bit1 done、bit2 err）；`0x1000`–`0x1FFC` 内存窗口 → SRAM cpu 端口；未对齐 / 未映射 / 只读写 → `pslverr`。
- `rtl/socdemo_dma.sv`：`start` 后取 4 字描述符（src / dst / len / next），搬 `len` 个字，`next != 0` 继续；链结束置 `done`，`irq_en` 时拉高 `irq`；`len == 0` → `err`。
- `rtl/socdemo_top_dut.sv`：装配 + 观测输出端口（两个 SRAM 端口的握手信号、`irq`）。
- `filelists/socdemo.dv.f`、`README.md`（语义真源：寄存器表、描述符布局、仲裁规则、中断时序、观测端口定义）。

### 任务 4　示例 tb（`examples/soc_minimal/tb/socdemo/`）

- `top/socdemo_if.sv`：`socdemo_mem_if`（`clk / rst_n / valid / ready / we / addr / wdata / rdata`）、`socdemo_irq_if`（`clk / rst_n / irq`）。
- `wrappers/socdemo_wrap.sv`：只做端口映射。
- `top/socdemo_top.sv`：例化 `dvstack_clk_rst_if` + `dvstack_vip_apb_if` + 两个 `socdemo_mem_if`（cpu / dma）+ `socdemo_irq_if` + wrapper；
  config_db 精确 scope `"uvm_test_top"` 下发 `clk_rst_vif` / `apb_vif` / `mem_cpu_vif` / `mem_dma_vif` / `irq_vif`；唯一 `run_test()`。
- `env/socdemo_pkg.sv`：
  - `socdemo_obs`（`kind` ∈ APB / MEM / IRQ，字段 addr / data / we / master / slverr / len + `convert2string`）；
  - `socdemo_apb_adapter extends dvstack_vip_adapter #(apb_txn, socdemo_obs)`；
  - `socdemo_mem_agent extends dvstack_agent_base #(socdemo_obs, socdemo_obs)` + `socdemo_mem_monitor extends dvstack_monitor_base #(socdemo_obs)`（采 SRAM 端口握手，`master` 由所在端口决定）；
  - `socdemo_irq_agent` / `socdemo_irq_monitor`（采 `irq` 上升沿）；
  - `socdemo_joint_checker extends dvstack_checker_base #(socdemo_obs)`：寄存器影子 + SRAM 影子 + 描述符链推演 + IRQ 计数 + 多主写冲突检测；
  - `socdemo_c_bridge extends dvstack_c_bridge_base`：`wait_ready` 等复位、`wait_tick` = `@(negedge apb_vif.clk)`、`c_write32` / `c_read32` 驱动 APB3 两相时序；
  - `socdemo_cfg extends dvstack_cfg_base`（`apply_cfg()` 读 `+DV_PA_*`）、`socdemo_env extends dvstack_base_env`：
    `create_components()` 建 APB VIP agent（`active = 0`）、两个 mem agent、irq agent、adapter、checker、桥（`cbridge.cfg = cfg`）；
    `connect_extra()` 接 `apb_agt.mon.ap → adapter.analysis_export → checker.act_imp`、`mem_*_agt.mon.ap → checker.act_imp`、`irq_agt.mon.ap → checker.act_imp`。
- `socdemo_tb.f`、`configs/cfg_default.yaml`。

### 任务 5　C 侧

- `c_cases/_shared/socdemo_drv.h` / `socdemo_drv.c`：寄存器偏移、`socdemo_write` / `socdemo_read`、`socdemo_wait_done(max_polls)`、`socdemo_clear_irq()`、`socdemo_fill_desc(...)`；
  只 include `dvstack_c_plat.h`（与 `_shared` 自己的头），DPI 可见符号带 `DVSTACK_C_API`。
- `c_cases/socdemo/selftest/<case>/<case>.c`：3 个正向 + 1 个负向；入口 `int <case>_main(void)`，结论只认 `dv_status`。

### 任务 6　case / testplan / testlist / 仓库文件

- `tests/socdemo/c/socdemo_tp01_01_c_01.sv`：描述符链（2 级）→ `start` → 轮询 `STATUS.done` → 目的区读回自检。
- `tests/socdemo/c/socdemo_tp01_02_c_01.sv`：中断路径（`irq_en = 1` → 轮询 `IRQ_PEND` → W1C 清中断 → 确认 `irq` 拉低）。
- `tests/socdemo/c/socdemo_tp02_01_c_01.sv`：多主一致性（CPU 窗口写与 DMA 写交错、区域不重叠 → 末尾全量读回）。
- `tests/socdemo/c/socdemo_tp02_02_c_01.sv`：负向（C 侧自检故意失败或触发写冲突 → 期望 FAIL；登记进 testplan，**不进 testlist**，用 `dv run` 单看退出码）。
- 每个 SV case：`set_config()` 里 `cfg.is_active = 0`；`build_env()` 建 env 并显式赋 vif；`run_test_sequence()` 留空（激励来自桥）。
- `testplan/socdemo_testplan.yaml`（F1 软件驱动 DMA 描述符链 / F2 中断 / F3 多主一致性，`method: [c]`，`coverage: []`）、
  `regress/testlists/socdemo_smoke.yaml`（3 个正向 case）、`dv.toml`（`duts = ["socdemo"]`、`sim = "verilator"`、`load = ["vip.apb"]`、`[[design]] path = "design"`）、
  `dv.lock`（`dv sync` 产物，提交）、`README.md`。

### 任务 7　单测

- `tests/test_c_cases.py`：`_shared` 的 sources / headers / incdirs 顺序；`c_cases/<dut>` 不存在时 `_shared` 不参与（四项全空）；
  `_shared` 里的 `main()` / 仿真器头 / `_main` 入口 → ERROR；`_shared` 里 DPI 可见符号缺 `DVSTACK_C_API` → ERROR；既有断言不变。
- 全量 `cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"` 绿。

### 任务 8　文档

- 新 `docs/soc_guide.md`：SoC 层形态（软件驱动 + 被动观测 + 联合检查）、中断为什么用轮询、描述符链与多主一致性怎么判、`_shared` 驱动复用与平台层替换、限制与排查清单。
- `docs/c_case_guide.md`：`_shared` 约定、中断轮询约定、硅后复用补充。
- `docs/framework_spec.md`（§3 树 `uvm_lib/checker/`、§6 hook 表、§16 `_shared` 与 C7、新增 §19 SoC 级复用、§11 变更记录）、
  `docs/methodology.md`（SoC 行）、`docs/reuse_guide.md`（新增 SoC 一节）、`src/dvstack/hdl/uvm_lib/README.md`（checker 行）、
  `.agent/CONTEXT.md`、`plan-verification-framework.md`（S11 ✅ + as-built）、本计划 §8 as-built。

### 任务 9　收敛验证

示例：`dv sync → dv lint → dv lint filelist → dv testplan check → dv build → dv run(逐 case，含负向) → dv regress`。
回归：`examples/ref_subsystem`（`dv lint` / `dv regress --cov` / `dv formal --config cfg_default` / `dv gate`）与 `examples/vip_minimal`（`dv lint` / `dv regress`）数字与 S3c as-built 一致。
全量单测。逐条核对 §5，记录数字与偏差。

---

## 5. 验收

| # | 验收项 | 判定 |
|---|---|---|
| A1 | `dvstack_checker_base` 进 `uvm_lib.f` / `dvstack_pkg.sv`，既有示例（minimal / ref_subsystem / vip_minimal）编译与结果不变 | 实跑 |
| A2 | `c_cases/_shared/` 的源与头进编译与 stamp，incdir 顺序确定；`c_cases/<dut>` 不存在时四项全空、filelist 与命令不变 | 单测 + 实跑 |
| A3 | `_shared` 里的 `main()` / 仿真器头 / `_main` 入口 / 缺 `DVSTACK_C_API` 都被 `dv lint` 拦住 | 单测 |
| A4 | `dv run -t socdemo_tp01_01_c_01`（描述符链）PASS，`c_status = 1`，`compared > 0`、`mismatches = 0` | 实跑 |
| A5 | `dv run -t socdemo_tp01_02_c_01`（中断）PASS；IRQ monitor 观测到的中断次数与 checker 期望一致 | 实跑 |
| A6 | `dv run -t socdemo_tp02_01_c_01`（多主一致性）PASS；checker 未报写冲突 | 实跑 |
| A7 | 负向 `socdemo_tp02_02_c_01` 判 FAIL、退出码非 0；`dv regress`（`socdemo_smoke`）全 job ok | 实跑 |
| A8 | 示例 `dv lint` / `dv lint filelist` / `dv testplan check` 无 error | 实跑 |
| A9 | ref_subsystem 与 vip_minimal 未受影响（`dv lint` OK、`dv regress --cov` 12/12、coverage PASS、formal 3/3、`dv gate` PASS 零 waiver；vip_minimal `dv regress` 6/6） | 实跑 |
| A10 | 全量单测绿；`docs/soc_guide.md` 覆盖形态、中断、描述符链、多主一致性、`_shared` 复用、限制 | 实跑 + 人工核对 |

---

## 6. 风险与回退

| # | 风险 | 应对 |
|---|---|---|
| R1 | 新 checker 基类与既有 `` `uvm_analysis_imp_decl `` 在 package scope 冲突 | 用独立后缀 `_chk`；先 `verilator --lint-only` 最小验证再接示例 |
| R2 | 被动观测的时序竞争：影子模型与 DUT 实际状态不同步（尤其两个 SRAM 端口同拍） | 观测按握手采样、影子按观测顺序应用；先跑单主 case，再跑交错 case；必要时两个端口各自保序 |
| R3 | 描述符链推演与 DMA 实际取指顺序不一致（如取指与搬运交叠） | checker 只在"取指完成"时推演下一步；示例 DUT 顺序化（取指 → 搬运 → 下一级），不做取指预取 |
| R4 | 中断轮询在 C 侧形成忙等，仿真时间被拉长 | `socdemo_wait_done(max_polls)` 带上限，超时 `dv_status(FAIL)`；case 规模小，轮询次数可控 |
| R5 | 示例 DUT（APB + 双端口 SRAM + DMA + 中断）写错，导致 checker 看起来像坏 | `design/README.md` 写清语义真源；先用单主 C case 定位，再开中断与交错 |
| R6 | `_shared` 约定破坏"无 `c_cases/<dut>` 的 dut 完全不变" | 只在 `c_cases/<dut>` 存在时追加；单测锁死四项全空 |
| R7 | Verilator 对多 interface / 多 agent 的编译与运行期问题 | 观测点走顶层端口而非层次引用；等待一律用 `@(posedge/negedge clk)` 轮询；二进制在项目 `build/` 下运行 |
| R8 | `dv sync` 需要下载 UVM（网络） | 不可用时从 `examples/ref_subsystem/.tools/` 复制（`.tools/` 已 gitignore，不提交） |

---

## 7. 实施顺序

任务 1（checker 基类 + 最小编译验证）→ 任务 2（`_shared` + 单测）→ 任务 3（DUT + README 语义）→
任务 4（tb：先 APB 被动 + 桥跑通一次 MMIO 往返）→ 任务 5 / 6（C 驱动与 case：先描述符链，再中断，最后多主一致性 + 负向）→
任务 7（单测补齐）→ 任务 8（文档）→ 任务 9（收敛验证）。
运行期不确定性集中在 DUT 与 checker 的时序，先跑通最小 MMIO 往返再铺开。

---

## 8. as-built

### 8.1 落地清单

| 任务 | 落地 |
|---|---|
| 1 checker 基类 | `src/dvstack/hdl/uvm_lib/checker/dvstack_checker_base.sv`；`uvm_lib.f` 加 `+incdir+checker`；`dvstack_pkg.sv` 在 scoreboard 之后 include |
| 2 `_shared` | `flow/csrc.py`（`SHARED_DIR_NAME` + `_shared_incdirs` + `c_sources` 追加）；`flow/lint.py`（`_shared` 纳入 C1/C2/C6 + 新增 C7）；`tests/test_c_cases.py` 8 项新单测 |
| 3 DUT | `examples/soc_minimal/design/rtl/socdemo_{sram,regs,dma,top_dut}.sv`、`filelists/socdemo.dv.f`、`README.md`（语义真源） |
| 4 tb | `tb/socdemo/{top/socdemo_if.sv,top/socdemo_top.sv,wrappers/socdemo_wrap.sv,env/socdemo_pkg.sv,socdemo_tb.f,configs/cfg_default.yaml}` |
| 5 C 侧 | `c_cases/_shared/socdemo_drv.{h,c}`；`c_cases/socdemo/selftest/` 4 个 case（3 正向 + 1 负向） |
| 6 case / 仓库文件 | `tests/socdemo/c/*.sv` 4 个；`testplan/socdemo_testplan.yaml`；`regress/testlists/socdemo_smoke.yaml`；`dv.toml`；`dv.lock`（`dv sync` 产物）；`README.md`；`.gitignore` |
| 7 单测 | `cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"` → **Ran 278 tests … OK**（基线 270 + 8） |
| 8 文档 | 新 `docs/soc_guide.md`；`docs/c_case_guide.md`（§2.1 `_shared`、§8.1 中断轮询、§7 stamp、§8 硅后）；`docs/framework_spec.md`（§2/§3/§6/§11/§16 + 新 §19）；`docs/methodology.md`（SoC 行）；`docs/reuse_guide.md`（新 §5 SoC 层）；`uvm_lib/README.md`（checker 行 + `check(T)` hook）；`.agent/CONTEXT.md`；主计划 S11 ✅ + as-built |

### 8.2 与本计划的偏差

| # | 计划 | as-built | 原因 |
|---|---|---|---|
| D1 | testplan 分 F1 描述符链 / F2 中断 / F3 多主一致性 | F1 = 软件驱动 DMA（TP-01.01 描述符链 + TP-01.02 中断）、F2 = 多主一致性（TP-02.01 + TP-02.02） | case 名必须与 TP 编号对应（`<dut>_tp<nn>_<mm>_c_<idx>`），中断归到 01.02 就只能与描述符链同属 nn=01 |
| D2 | （未写） | 检查器报错后**继续按 DUT 实际行为推进模型**，只记录一次观测里的首个失败原因；影子写按 `!t.slverr` 跟随 DUT 是否接受 | 提前 `return` 会让模型与 DUT 脱同步，负向 case 从 1 条真实错误变成几十条级联错误 |
| D3 | （未写） | `final_check()` 打一行 `uvm_info`（`irq_seen` / `irq_exp` / `dma_idle`） | A5 要求核对中断计数，需要可见数字 |
| D4 | T4 备选"tb 侧自写 `uvm_subscriber`"列为待裁决偏差 | 未采用；按批准的 T4 落地 `dvstack_checker_base` | 用户批准计划时已定 |

### 8.3 验收核对

| # | 结果 |
|---|---|
| A1 | `dvstack_checker_base` 进 `uvm_lib.f` / `dvstack_pkg.sv`；minimal（5/5）、ref_subsystem（12/12、coverage PASS、formal 3/3、gate PASS 零 waiver）、vip_minimal（6/6）结果不变 |
| A2 | `soc_minimal` 编译命令行含 `c_cases/_shared/socdemo_drv.c` 与 `-I…/c_cases/_shared`；单测锁死 `c_cases/<dut>` 不存在时四项全空 |
| A3 | 单测覆盖 `_shared` 的 `main()` / 仿真器头 / `_main` 入口 / 缺 `DVSTACK_C_API` 四种 ERROR |
| A4 | `dv run -t socdemo_tp01_01_c_01` PASS：`compared=117 mismatches=0 c_status=1` |
| A5 | `dv run -t socdemo_tp01_02_c_01` PASS：`compared=73 mismatches=0 c_status=1`，`final: irq_seen=1 irq_exp=1 dma_idle=1` |
| A6 | `dv run -t socdemo_tp02_01_c_01` PASS：`compared=175 mismatches=0 c_status=1`，无写冲突 |
| A7 | `dv run -t socdemo_tp02_02_c_01` FAIL、退出码 1（`compared=84 mismatches=8`，8 个字各一次写冲突）；`dv regress`（`socdemo_smoke`）3/3 ok |
| A8 | 示例 `dv lint` / `dv lint filelist` / `dv testplan check` 全 OK |
| A9 | ref_subsystem：`dv lint` OK、`dv regress --cov` 12/12、coverage PASS（line 100.0 / toggle 68.7 / branch 98.15 / expr 95.28，gaps 0、unregistered 0）、formal 3/3、`dv gate` PASS 零 waiver；vip_minimal：`dv lint` OK、`dv regress` 6/6 |
| A10 | 单测 278 项全绿；`docs/soc_guide.md` 覆盖形态、中断、描述符链、多主一致性、`_shared` 复用、限制与排查 |

### 8.4 未做项

按 T14：不做 CPU / ISA 模型、不做 riscv-dv / Spike；不做 AXI4 SoC 通道；不做 SoC 级 formal / coverage / gate 数字；不做 C 侧构建系统；不改 `tb/soc/` 脚手架目录；不做多 dut 仓库（T12）；未碰 `examples/async_fifo_formal/`。

