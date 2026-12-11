# S3b RAL（寄存器模型接入）实施计划

状态：**已完成**（范围：**dv 只读入外部工具已生成的 `uvm_reg` 模型，不自己编译 SystemRDL**），as-built 见 §8。
依赖 S3 / S6 已完成；S10 已提交（8760305）。
主计划条目：`plan-verification-framework.md` 的 `### S3b 寄存器模型（外部生成的 uvm_reg 接入）✅ 已完成`。

---

## 0. 关键取舍

| # | 取舍 | 决定 | 说明 |
|---|---|---|---|
| T1 | 模型来源 | **外部工具生成，dv 只读入**：`ral/*.sv` 是 user repo 里已生成好的 UVM 寄存器模型（用户服务器上的寄存器工具产物），`dv build` 只把它挂进 files.f | 用户确认：服务器上已有工具把寄存器描述转成 UVM RAL 模型。dv 不引入 peakrdl / SystemRDL 编译器，框架**零新依赖** |
| T2 | `.rdl` | dv **不读、不编译** `.rdl`；它只是用户侧真源，示例里保留一份仅作说明 | 原主计划"只接受 SystemRDL 输入"按用户决定改为"只接受已生成的 SV 模型" |
| T3 | 位置约定 | `ral/*.sv`（user repo 根下，与 `formal/`、`coverage/`、`signoff/` 同级）；多个文件按文件名排序全部挂进同一段 | 兼容外部工具一次吐多个文件的情况 |
| T4 | 接入方式 | `uvm_lib/ral/` 新增两个基类：`dvstack_ral_base`（build_phase 建模型/加锁/复位，connect_phase 挂 sequencer+adapter+auto-predict，hook 只留 mapping 类）与 `dvstack_reg_adapter_base #(BUS_TXN)`（hook 只留 `create_txn()`/`fill_op()`） | 与现有 base 一致：流程固化在基类，用户不覆盖 phase |
| T5 | frontdoor 响应通路 | `adapter.provides_responses = 0` + **bus driver 在 `drive_item(req)` 里原地写回 `rdata`/`slverr`**；**不改 `dvstack_driver_base`** | 依据 F2：`provides_responses=0` 时 `uvm_reg_map` 对同一个 bus item 调 `bus2reg` |
| T6 | backdoor | 基类留 `backdoor` 开关 + `get_hdl_path_root()`；不支持 HDL backdoor 的后端往 files.f 追加 `+define+DVSTACK_NO_HDL_BACKDOOR`，该宏下 `backdoor=1` 直接 `uvm_fatal`；backend 契约加 `hdl_backdoor_supported`（Verilator False / VCS True） | F1：`+define+UVM_NO_DPI` 下 `uvm_hdl_*` 是 fatal stub，编译能过、运行即 fatal |
| T7 | 预测策略 | 基类固定 `map.set_auto_predict(1)`；**不引入 `uvm_reg_predictor`** | predictor 需按 bus txn 类型参数化并接 monitor ap，留作手册里的可选写法 |
| T8 | 示例 DUT | **不改 refsub RTL**（保住 S10 as-built 的 coverage/formal/gate 数字）；示例自带一份 `ral/refsub_ral_pkg.sv`（外部工具生成物，提交进仓库） | 主计划"⑤ 示例 DUT 补寄存器"改为"示例补寄存器模型"，记为偏差 |
| T9 | 示例 case | 新增一条 dir case `refsub_tp05_01_dir_01` + 新 feature F5 / `TP-refsub-05.01`（P0，`coverage: []`，进 smoke testlist → 12 job） | RAL 走同一个 APB agent，每个 APB 事务仍被现有 scoreboard + C golden 校验；case 自身再显式比对 RAL 读回值/镜像值与总线读 |
| T10 | lint | `ral/*.sv` 的文件名词干视为允许的 `<x>_pkg` import（否则 `lint_structure` 对 `import <x>_pkg::*` 报 WARN） | F10；按文件名词干判断，不写死命名规范 |
| T11 | 不做的事 | dv 不生成模型（不接 peakrdl / SystemRDL 编译器）；`dv init` 不渲染 `ral/`；不做 `dv lint` 的模型检查；不改 `dvstack_driver_base`；不引入 predictor / 内置 register sequence 库（hw_reset、bit_bash 等） | 保持 story 边界 |
| T12 | 回退预案 | 若运行期 frontdoor 卡在 `end_event.wait_on()` 或 `provides_responses=0` 不通 → 方案 B：给 `dvstack_driver_base` 加可选 `create_response(req)` hook + `item_done(rsp)`，adapter 置 `provides_responses=1` | 见 R1；方案 B 会动框架 driver 基类，需在 as-built 里记偏差 |

---

## 1. 目标

user repo 里放一份外部工具生成的 `uvm_reg` 寄存器模型（`ral/*.sv`），`dv build` 自动把它挂进编译；
示例里用 `ral.write/read`（frontdoor）访问 refsub 的 APB 寄存器，读回值与总线读、scoreboard 影子模型一致；
手册说明放什么文件、frontdoor 的两条硬约束、backdoor 为什么只留给 VCS。

---

## 2. 现状事实（已核实）

- **F1 UVM reg 层现状**：`examples/ref_subsystem/.tools/verilator-uvm/src` 是 Accellera UVM 1800.2-2020（kit 2020.3.1）；
  `src/uvm_pkg.sv:60` 无条件 `include reg/uvm_reg_model.svh`，reg 层今天就在编译。
  `src/dpi/uvm_dpi.svh:46-50` 在 `+define+UVM_NO_DPI` 下置 `UVM_HDL_NO_DPI` 等，`src/dpi/uvm_hdl.svh:144-181` 给纯 SV stub（调用即 `uvm_report_fatal`）。
  → frontdoor 全可用；backdoor 编译能过但运行即 fatal。
- **F2 frontdoor 响应通路**：`src/reg/uvm_reg_map.svh:1984-1993`（`perform_accesses`）：
  `provides_responses=1` → `rw_parent_seq.get_base_response(...)` + `bus2reg(bus_rsp, rw_access)`；
  `=0` → `bus2reg(bus_req, rw_access)`，**用的是 driver 拿到的同一个 item 对象**。
  `src/dvstack/hdl/uvm_lib/agent/dvstack_driver_base.sv:19-25` 是 `get_next_item → drive_item(req) → item_done()`，无 response 参数。
  → 选 `provides_responses=0` + driver 原地写回，框架 driver 基类零改动。
- **F3 父序列**：`uvm_reg_map.svh:1823-1827` 在 `rw.get_parent_sequence()==null` 时 `new uvm_reg_seq_base`（`:72-80`）做代理；
  `seq/uvm_sequence_base.svh:1051-1056` 的 `start_item` 未显式给 sequencer 时回落到 `item.get_sequencer()`，
  而 `perform_accesses` 已先 `bus_req.set_sequencer(sequencer)`（`:1965`）；`uvm_sequencer_base::wait_for_grant` 只做 `m_register_sequence`，
  不要求父序列自己的 sequencer 是目标 sequencer（refsub vseq 已有跨 sequencer 起序列的先例）。
  → RAL 访问可直接从 test 的 `run_test_sequence()` 发起，不必显式 `.parent()`。
- **F4 end 事件**：`perform_accesses` 在 `finish_item` 后 `end_event.wait_on()`（`:1976-1982`）；事件由 `uvm_transaction::end_tr()` 触发
  （`base/uvm_transaction.svh:825-851`），而 `finish_item` 仅在 `is_auto_item_recording_enabled()` 为真时调 `sequencer.end_tr(item)`
  （`seq/uvm_sequence_base.svh:1109-1112`），默认 `m_auto_item_recording = 1`（`seq/uvm_sequencer_base.svh:385-387`）。
  → 默认不会挂；**用户若 `disable_auto_item_recording()`，frontdoor 会挂死在 `wait_on()`** —— 手册必须写明。
- **F5 预测与读回检查**：`m_check_on_read` 默认 0（`uvm_reg_map.svh:600`）；auto-predict 在 `uvm_reg.svh:2032/2360`、
  `uvm_reg_field.svh:1611/1736` 生效。→ 基类设 `set_auto_predict(1)`；读回值比对必须由 case 显式做。
- **F6 外部模型形态（spike 已验证）**：用 peakrdl-uvm 2.4.0 从 refsub 五个寄存器生成的 `refsub_ral_pkg.sv`：
  单文件 `package refsub_ral_pkg`；block 类名 = `addrmap` 标识符（`refsub_regs extends uvm_reg_block`）；
  reg 类名 `<addrmap>__<REG>`；**生成的 `build()` 不调 `lock_model()`、不注册 factory**；
  `default_map = create_map("reg_map", 0, 4, UVM_NO_ENDIAN)`；`sw=r;hw=w` 的 field 生成 `volatile=1`。
  → 基类用 `if (!model.is_locked()) model.lock_model();` 兜住两种工具行为；`create_model()` 由用户 hook 自己 `new` + `build()`。
- **F7 spike 编译结论**：该生成包在
  `verilator --lint-only -Wno-fatal +define+UVM_NO_DPI +incdir+<uvm src> uvm_pkg.sv refsub_ral_pkg.sv dummy_top.sv --top-module dummy_top`
  （Verilator 5.050）下**零 error / 零 warning**。
- **F8 filelist 段序**：`src/dvstack/flow/filelist.py:94-147` 为 uvm → uvm_lib → component → design → tb → tests → tb config defines。
  → RAL 段必须排在 **design 之后、tb 之前**（env package 与 tests 都要 import 它）。
- **F9 stamp**：`flow/build.py:26-48` 的 `_tracked_files`/`_stamp` 覆盖 `files` 里的每个路径 + `+incdir+`/`-y` 目录下的 HDL 文件；
  `ral/*.sv` 作为普通源文件进 `files` 即可，无需特殊处理。
- **F10 lint**：`src/dvstack/flow/lint.py:111-113` 对 `import <x>_pkg::*` 且 `<x>` 不在 `duts`/`FRAMEWORK_PKGS` 报 WARN；
  只扫 `tb/<dut>/**` + `tests/<dut>/**`，`ral/` 下的模型不受检（生成代码不该被用户规则卡）。
- **F11 示例现状**：`examples/ref_subsystem/tb/refsub/env/refsub_pkg.sv`：
  txn `refsub_apb_txn`（`:110-125`，字段 `write/addr[7:0]/data[31:0]/rdata[31:0]/slverr/t_access`，无 `do_copy`）；
  driver `drive_item()`（`:208-222`）**不采样 `prdata`/`pslverr`、不写回 item**；
  monitor `observe()`（`:225-249`）已填 `rdata`/`slverr`；scoreboard `refsub_apb_scoreboard`（`:271-299`）用影子 `refsub_model` + C golden 比对；
  `connect_extra()`（`:879-892`）接 `apb_drv.exp_ap → apb_sb.exp_imp`、`apb_agt.mon.ap → apb_sb.act_imp`；
  test hook 是 `run_test_sequence(uvm_phase)`；smoke testlist `regress/testlists/refsub_smoke.yaml` 现 7 条 test / 11 job。
- **F12 refsub 寄存器语义**（`design/README.md:18-33`、`design/rtl/refsub_apb_regs.sv`）：
  ID 0x00 RO `0x5245_4653`（写→PSLVERR）；SCRATCH 0x04 RW；STATUS 0x08 RO `{16'h0, fifo_count[7:0], 6'h0, full, empty}`（读时快照，写→PSLVERR）；
  CTRL 0x0C RW，bit0 写 1 → 下一拍 `flush_q` 拉高并自清、读回 `flush_q`；MAX_LEN 0x10 RO = `MAX_LEN` 参数（两个 cfg 都是 8）；
  未映射/未对齐 → PSLVERR、读 0。

---

## 3. 范围

**做**：`ral/*.sv` 挂进 files.f（ral 段）+ stamp；`dvstack_ral_base` + `dvstack_reg_adapter_base`；backdoor 开关与后端能力宏；
lint 放行模型包 import；refsub 示例（模型文件 + adapter + ral + driver 写回 + 一条 dir case + testplan/testlist）；
`docs/ral_guide.md` 与 spec/CONTEXT/主计划 as-built；单测。

**不做**：见 T11。

---

## 4. 任务分解

### 任务 1　filelist 接缝
- `src/dvstack/flow/filelist.py`：新增 `ral_files(root)`（`ral/*.sv` 存在则按文件名排序、resolve 成绝对路径，否则空列表）；
  在 design 段之后、tb 段之前插 `section("ral")` 并把文件同时进 `lines` 与 `files`。
- 无 `ral/` 目录或目录为空 → 不产生该段，其它仓库（`examples/minimal`、单测 fixture）行为不变。

### 任务 2　后端 backdoor 能力
- `backends/base.py` 加 `hdl_backdoor_supported = False`；`verilator.py` 保持 False；`vcs.py` 置 True。
- `flow/build.py`：不支持时往 files.f 的 `lines` 追加 `+define+DVSTACK_NO_HDL_BACKDOOR`（在 tb config defines 之前或之后均可，需在 `build_filelist()` 返回后追加）。

### 任务 3　uvm_lib RAL 基类
- 新 `src/dvstack/hdl/uvm_lib/ral/dvstack_ral_base.sv`：
  - `extends uvm_component`；成员 `uvm_reg_block model; uvm_reg_map map; uvm_reg_adapter adapter; uvm_sequencer_base sqr; bit backdoor;`
  - `build_phase`：`model = create_model()`（null → fatal）→ `adapter = create_adapter()`（null → fatal）→
    `if (!model.is_locked()) model.lock_model()` → `map = model.default_map`（null → fatal）→ `model.reset()`。
  - `connect_phase`：`sqr = get_sequencer()`（null → fatal）→ `map.set_sequencer(sqr, adapter)` → `map.set_auto_predict(1)` →
    backdoor 分支（`DVSTACK_NO_HDL_BACKDOOR` 下 fatal，否则 `model.set_hdl_path_root(get_hdl_path_root())`）→ `apply_mapping()`。
  - hook：`create_model()` / `create_adapter()` / `get_sequencer()` / `get_hdl_path_root()` / `apply_mapping()`（默认返回 null / 空串 / 空实现）。
  - 挂 sequencer 放 `connect_phase`：避开"子组件 build 顺序"，RAL 组件可能被 env 先于 agent 创建。
- 新 `src/dvstack/hdl/uvm_lib/ral/dvstack_reg_adapter_base.sv`：
  - `class dvstack_reg_adapter_base #(type BUS_TXN = uvm_sequence_item) extends uvm_reg_adapter;`
  - 构造里 `provides_responses = 0; supports_byte_enable = 0;`
  - `reg2bus(rw)` → `create_txn(rw)`（null → fatal）；`bus2reg(bus_item, rw)` → `$cast` 到 `BUS_TXN`（失败 fatal）→ `fill_op(txn, rw)`。
- `dvstack_pkg.sv` 按依赖顺序 include 这两个文件；`uvm_lib.f` 不变。

### 任务 4　示例接入（`examples/ref_subsystem`）
- 新 `ral/refsub_ral_pkg.sv`：外部工具生成的寄存器模型（提交进仓库）。生成依据的寄存器描述另存 `ral/refsub.rdl` 仅作说明，dv 不读它。
  volatile 选择：ID `sw=r;hw=r;reset=32'h5245_4653`；SCRATCH `sw=rw;hw=r`；STATUS 各域 `sw=r;hw=w`（DUT 驱动）；
  CTRL.flush `sw=rw;hw=w`（自清脉冲、读回 `flush_q`）、CTRL.rsvd `sw=rw;hw=r`；MAX_LEN `sw=r;hw=w`（值来自参数，不写死）。
- `tb/refsub/env/refsub_pkg.sv`：
  - `import refsub_ral_pkg::*;`
  - `refsub_apb_reg_adapter extends dvstack_reg_adapter_base #(refsub_apb_txn)`：`create_txn` 用 `rw.kind/addr/data` 造 txn；
    `fill_op` 把 `txn.rdata` 填进 `rw.data`（读）、`txn.slverr` 映射 `UVM_NOT_OK/UVM_IS_OK`。
  - `refsub_ral extends dvstack_ral_base`：`create_model()` → `refsub_regs m = new("refsub_regs"); m.build(); return m;`；
    `create_adapter()` → 新 adapter；`get_sequencer()` → env 的 `apb_agt.sqr`。
  - env `create_components()` 里创建 `ral` 并暴露 `env.ral`（声明为 `refsub_ral`）。
  - `refsub_apb_driver.drive_item()`：在 access 拍（`psel && penable && pready`）把 `prdata`/`pslverr` 写回 `req`（RAL 读的前提）。
- 新 `tests/refsub/directed/refsub_tp05_01_dir_01.sv`（继承 `dvstack_base_test`，实现 `create_cfg`/`build_env`/`run_test_sequence`）：
  RAL frontdoor 写 SCRATCH → RAL 读回断言等于写入值、镜像值同步 → 普通 APB 读 SCRATCH 与 RAL 值比对；
  RAL 读 ID 断言 `0x5245_4653`；RAL 写 ID 断言 `UVM_NOT_OK`；RAL 读 STATUS / MAX_LEN 状态 OK 且与总线读一致；
  全部访问仍走 APB agent，由现有 scoreboard + C golden 校验。
- `testplan/refsub_testplan.yaml` 加 feature F5「寄存器模型」+ `TP-refsub-05.01`（P0，`method: [dir]`，`cases: [refsub_tp05_01_dir_01]`，
  `coverage: []`，`configs: all`，`status: passing`）；`regress/testlists/refsub_smoke.yaml` 加一条。

### 任务 5　lint 放行
- `flow/lint.py`：`lint_structure` 里把 `ral/*.sv` 的文件名词干加入允许的 `<x>_pkg` 集合（存在 `ral/` 才生效）。

### 任务 6　单测
- `tests/test_flow_filelist.py` / `tests/test_flow_lint.py` / `tests/test_flow_build.py` 补：ral 段位置（design 之后 / tb 之前）、
  多文件按名排序、无 `ral/` 时无该段、lint 放行与未放行两种情形、backdoor 宏按后端能力出现。
- 全量 `cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"` 绿。

### 任务 7　文档
- 新 `docs/ral_guide.md`：放什么文件（外部工具生成物，`ral/*.sv`）、模型形态要求（`uvm_reg_block`、default_map、lock 与否均可）、
  hook 怎么写、frontdoor 两条硬约束（driver 必须写回响应；不得 `disable_auto_item_recording()`）、backdoor 为什么只留给 VCS、
  换 DUT 要改什么、常见报错。
- `docs/framework_spec.md`（§7 filelist 段序、§9、§11 changelog、§2 档位）、`.agent/CONTEXT.md`、
  `plan-verification-framework.md`（S3b 行 ✅ + as-built 要点）、本计划末尾 as-built。

### 任务 8　收敛验证
`dv lint → dv build → dv run -t refsub_tp05_01_dir_01 --config cfg_default`；
`dv regress --cov`（12 job）；`dv coverage`；`dv formal`；`dv gate`；全量单测；逐条核对 §5；记录数字与偏差。

---

## 5. 验收

| # | 验收项 | 判定 |
|---|---|---|
| A1 | `dv build` 的 files.f 里 `# ral` 位于 `# design` 与 `# tb` 之间，且列出 `ral/*.sv` 绝对路径 | 人工核对 + 单测 |
| A2 | 无 `ral/` 的仓库（`examples/minimal`、单测 fixture）files.f 无 ral 段，行为与今天一致 | 单测 + 实跑 |
| A3 | `dv run -t refsub_tp05_01_dir_01 --config cfg_default` PASS，`DV_RESULT` 行正常 | 实跑 |
| A4 | RAL 读回值与总线读一致、镜像值与写入值一致（case 内显式断言）；写只读寄存器返回 `UVM_NOT_OK` | case 断言 + 实跑 |
| A5 | `backdoor=1` 在 Verilator 下立即 fatal 且信息明确（临时试验验证，不留 case） | 实跑 |
| A6 | `dv regress --cov` 12/12 ok；`dv coverage` PASS（functional 100%、gaps 0）；`dv formal` 3/3 ok；`dv gate` PASS、waiver 0、warning 0 | 实跑 |
| A7 | `dv lint` 无新增 warning；全量单测 OK | 实跑 |
| A8 | `docs/ral_guide.md` 覆盖模型文件要求、hook 写法、frontdoor 两条硬约束、backdoor 限制、换 DUT 清单 | 人工核对 |

---

## 6. 风险与回退

| # | 风险 | 应对 |
|---|---|---|
| R1 | frontdoor 运行期卡在 `end_event.wait_on()`（如 auto item recording 被关）或 `provides_responses=0` 不通 | 任务 4 先最小验证；不通则走 T12 方案 B（改 `dvstack_driver_base` 加 `create_response` hook + `provides_responses=1`），并在 as-built 记偏差 |
| R2 | auto-predict 对读不更新镜像值 | case 不依赖镜像值做判定，改为读回值与期望/总线读直接比对；必要时显式 `model.predict()` |
| R3 | 生成包在完整 `--binary --assert --trace` 编译下出问题（spike 只过了 lint-only） | 任务 4 首轮即完整编译；有问题则按工具选项调整模型文件本身（框架不生成，不受影响） |
| R4 | 窄寄存器 / 非 4 字节 bus width | 本 story 不做；示例模型 `create_map(..., 4, ...)` 与 APB 32-bit 一致 |
| R5 | 覆盖率把 `ral/` 下的模型代码计入 scope 造成 warn | 确认 `coverage/refsub.yaml` 的 `scope: [design]` 按路径过滤（`ral/` 不在 design 下）；若被计入则在 scope 里显式排除 |
| R6 | gate 的 regress `testlist.sha256` 因新增 case 变化 | 预期内，收敛时重跑 regress |

---

## 7. 实施顺序

任务 1 → 2 → 3 → 4（含 frontdoor 运行期验证，必要时回退 T12）→ 5 → 6 → 7 → 8。
任务 4 是唯一有运行期不确定性的环节，先做最小可跑验证再铺开文档与单测。

---

## 8. as-built

### 落地内容

| 任务 | 实际改动 |
|---|---|
| 1 filelist 接缝 | `flow/filelist.py`：`ral_files(root)`（`ral/*.sv` 按文件名排序）+ `build_filelist()` 在 design 之后、tb 之前插入 `# ral` 段 |
| 2 后端 backdoor | `backends/base.py` / `verilator.py`（False）/ `vcs.py`（True）新增 `hdl_backdoor_supported`；`flow/build.py` 在不支持时追加 `+define+DVSTACK_NO_HDL_BACKDOOR` |
| 3 uvm_lib 基类 | `hdl/uvm_lib/ral/dvstack_ral_base.sv`、`dvstack_reg_adapter_base.sv`；`uvm_lib.f` 加 `+incdir+ral`；`dvstack_pkg.sv` include 两个基类 |
| 4 示例接入 | `examples/ref_subsystem/ral/{refsub_ral_pkg.sv,refsub.rdl}`；`refsub_pkg.sv` 加 `import refsub_ral_pkg::*;`、APB driver 响应写回、`refsub_apb_reg_adapter`、`refsub_ral`、env 在 active 时创建 `ral`；新 case `tests/refsub/directed/refsub_tp05_01_dir_01.sv` |
| 5 lint 放行 | `flow/lint.py`：`<x>_pkg` import 放行 `ral/*.sv` 的文件名词干 |
| 6 单测 | `tests/test_flow_filelist.py`（ral 段位置/排序/无目录无段）、`test_flow_lint.py`（ral 包 import 不告警）、`test_flow_build.py`（`DVSTACK_NO_HDL_BACKDOOR` 随后端能力出现/消失）；全量 258 个 OK |
| 7 文档 | 新增 `docs/ral_guide.md`；`docs/framework_spec.md` 新增 §17 + §2/§3/§6/§9/§11 更新；`.agent/CONTEXT.md` 与主计划同步 |
| 8 收敛验证 | 见下 |

### 与计划的偏差

- **新增 `set_map_endianness()`（计划外）**：peakrdl-uvm 2.4.0 无字节序相关选项，生成的 `default_map` 固定是 `create_map("reg_map", 0, 4, UVM_NO_ENDIAN)`；UVM 1800.2 下任何物理地址计算都报 `UVM/REG/MAPNOENDIANESS` 并把全部寄存器塌到同一地址（`maps to same address` 警告 + 读写全错、build 期即 `BUILDERR` fatal）。`uvm_reg_map` 没有 `set_endian`，`m_endian` 是 local、`add_reg` 禁止重复添加，所以只能 `configure()` 重配；固化成 `dvstack_ral_base::set_map_endianness(blk, endian, byte_addressing=1)`，示例在 `create_model()` 里 `lock_model()` 之前调用。
- **T12 方案 B 未触发**：`provides_responses=0` + driver 原地写回一次跑通，框架 driver 基类未改。
- **T11 保持**：dv 不生成模型、`dv init` 不渲染 `ral/`、不引入 predictor 与内置 register sequence 库。

### 运行期事实（实测）

- frontdoor：`uvm_reg_map` 在 `finish_item` 后对 driver 拿到的同一个 item 调 `bus2reg`；case 直接在 `run_test_sequence()` 里 `m.REG.write/read(status, data, UVM_FRONTDOOR)`（parent sequence 为 null 时 map 自建 `uvm_reg_seq_base` 代理），不需要手写序列。
- auto item recording 默认开启，`end` event 正常触发，frontdoor 不挂。
- 写只读寄存器：总线回 PSLVERR → `rw.status = UVM_NOT_OK` → UVM 跳过预测并发一条 `PREDICT_NOK` warning（warning 不计入 PASS/FAIL），镜像值保持不变。
- RAL 事务与手写序列事务走同一条 driver → `exp_ap` / monitor → scoreboard 通路，8 个 APB 访问全部被影子模型 + C golden 比对（`matched=8 pending_exp=0`）。

### 验收结果

| 验收 | 结果 |
|---|---|
| A1 files.f 的 `# ral` 位置与绝对路径 | OK（单测 + 实跑核对） |
| A2 无 `ral/` 的仓库 files.f 不变 | OK（单测） |
| A3 `dv run -t refsub_tp05_01_dir_01 --config cfg_default` | PASS，`DV_RESULT … STATUS=PASS`，UVM_ERROR 0 / UVM_FATAL 0 |
| A4 读回值 / 镜像值 / 只读写 `UVM_NOT_OK` | case 内显式断言全过 |
| A5 backdoor 守卫 | 临时置 `backdoor=1` 实跑：`UVM_FATAL [DVSTACK_RAL] 当前后端不支持 HDL backdoor…`（`dvstack_ral_base.sv:35`），test FAIL；验证后已还原 |
| A6 收敛 | `dv regress --cov` 12/12 ok（`refsub_smoke_20261211_bc8046_r2`）；`dv coverage` PASS（line 100.0 / toggle 68.7 / branch 98.15 / expr 95.28，gaps 0、unregistered 0）；`dv formal --config cfg_default` 3/3 ok（含 `expect: cex`）；`dv gate` PASS、waiver 0、warnings 0 |
| A7 lint / 单测 | `dv lint` OK、`dv testplan check` OK、单测 258 个 OK |
| A8 手册 | `docs/ral_guide.md`（目录与编译顺序、两个基类 hook、最小接入、三条运行期约束、排查清单） |

未做（保留给后续）：VCS 后端验证；跨多拍访问的字节序约定；register sequence 库与 predictor 写法。
