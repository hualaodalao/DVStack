# S3c 协议 VIP 导入与加载 实施计划

状态：**已批准，已实施完成**（用户追加要求：同时提供 AXI4 master/slave VIP）。
依赖 S1 / S6（components.yaml、`dv sync`、`dv.lock`、filelist 的 component 段、`dvstack_vip_adapter`）已完成；S3b 已提交（`d79e8db`）。
主计划条目：`plan-verification-framework.md` 的 `### S3c 协议 VIP 导入与加载`。
用户已定方向：**做 S3c**；VIP **由框架自带**（不引入三方 VIP）；**APB3 + AXI4 两个协议**，
其中 **AXI4 master 用来发激励，AXI4 slave 用来当一个 AXI memory**。

---

## 0. 关键取舍

| # | 取舍 | 决定 | 说明 |
|---|---|---|---|
| T1 | VIP 来源 | 框架自带，放 `src/dvstack/hdl/vip/{apb,axi}/`，登记为 `vip.apb` / `vip.axi` | 用户已选；wheel 的 `hdl/**/*` package-data 已覆盖 |
| T2 | VIP 依赖 | **只依赖 `uvm_pkg`**（不 import `dvstack_pkg`） | 同时是"三方 VIP 怎么接"的样板：接入靠 tb 侧的 `dvstack_vip_adapter` |
| T3 | 协议范围 | **APB3**（32 位 addr/data、零等待 + 等 `pready`）+ **AXI4**（master 发激励 / slave 当内存） | 不做 AXI4-Lite VIP、不做 AXI4 协议检查器 |
| T4 | AXI4 位宽 | 固定 `IDW=4`、`ADDR_W=32`、`DATA_W=32`（interface 不带 parameter） | 参数化 interface 与无参 virtual interface 句柄在 Verilator 下不匹配；改位宽 = 改 VIP 源码 |
| T5 | AXI4 信号面 | 只做 AW/W/B/AR/R 必需信号（id/addr/len/size/burst/valid/ready、wdata/wstrb/wlast、rdata/rresp/rlast、bresp）；**不含** prot/cache/qos/region/lock/user | 最小可用面；文档写明 |
| T6 | AXI4 burst | 支持 `INCR` 与 `FIXED`；`WRAP` 由 slave responder 回 `SLVERR` 且不改内存 | 内存模型对 WRAP 的语义各家不同，最小 VIP 明确拒绝 |
| T7 | AXI4 响应顺序 | slave responder **按接受顺序**回响应（每 ID 天然保序），不做跨 ID 乱序；`resp_latency` 可配 | 乱序留作后续；示例用 1~2 outstanding 验证 master 的流水线 |
| T8 | 观测通路 | **不做独立 passive monitor**；master driver 与 slave responder 各带 `uvm_analysis_port #(axi_txn) ap`，在**事务完成时**发布 | 两者都直接采样总线，等价于各自侧的观测；passive-only 监视留给 S11（SoC 级） |
| T9 | master item 生命周期 | driver 在**请求发出后立即 `item_done()`**，响应异步填回 item 并置 `completed`；序列用 `item.wait_done()` 取结果；`max_outstanding` 控制并发 | 这样 sequencer 握手不会把并发压成 1；默认 `max_outstanding = 4` |
| T10 | 响应写回 | APB driver 在 access 握手后把 `prdata`/`pslverr` 写回 `req`；AXI master driver 把 `rdata[]`/`rresp[]`/`bresp` 填回 `req` | 与 S3b frontdoor 约束同构，VIP txn 可直接喂 `dvstack_reg_adapter_base`（示例不做 RAL） |
| T11 | 期望通路 | tb 侧序列/模型写 `sb.exp_imp`；实际侧来自 VIP 的 `ap`（经 `dvstack_vip_adapter`） | 与 `demo_c_bridge` 同构；基类 scoreboard 是 in-order 比对，示例保持响应顺序一致 |
| T12 | 示例位置 | 单个自包含 `examples/vip_minimal/`（dut `vipdemo`） | 不动 `examples/minimal`（DUT 非 APB）、不动 `examples/ref_subsystem`（自写 agent 上绑着 S3b 的 RAL adapter，且要保住 S10 签核数字） |
| T13 | 示例 DUT | 一个 DUT 同时带 **APB3 从口**（配置/状态）+ **AXI4 从口**（内部 RAM，供 master VIP 发激励）+ **AXI4 主口**（copy engine，访 slave VIP 内存） | 三个口各对应一个 VIP 角色，一个示例覆盖全部加载与接入路径 |
| T14 | lint | ① `lint_structure` 放行**已加载组件**提供的 `<x>_pkg`（从 `dv.lock` 的 `[[component]]` 目录取 `*_pkg.sv` 词干，vip 用 `PKG_DIR` 作 base）；② `lint_filelists` **增加 component filelist 检查**（复用 `lint_design_filelist`） | ① 否则 tb 里 `import dvstack_vip_axi_pkg::*` 会 WARN；② 今天组件 filelist 完全不受检，`reuse_guide` §4 的说法对组件并不成立 |
| T15 | 不做的事 | 不做 component `depends`；不做 lock 版本陈旧检查；vip 不记 `sha256`；不做 AXI passive monitor / 协议检查器 / 乱序响应 / sequence 库；不改 `dvstack_vip_adapter`；不把 refsub 的 agent 换成 VIP；不碰 `examples/async_fifo_formal/` | 保持 story 边界 |
| T16 | 验证链 | 示例：`dv sync → dv lint → dv testplan check → dv build → dv run(逐 case) → dv regress`；另跑 ref_subsystem `dv lint / dv regress --cov / dv gate` 确认未受影响；全量单测 | 与 S3b 一致 |

---

## 1. 目标

框架随 wheel 提供两个可直接用的最小 VIP：APB3（master）与 AXI4（master 发激励 + slave 内存模型）。
用户只在 `dv.toml [components].load` 里写 `vip.apb` / `vip.axi`，`dv sync` 登记、`dv build` 挂进 `files.f`；
示例 tb 用 VIP agent 替换自写 agent，经 `dvstack_vip_adapter` 送 scoreboard，跑通 `dv run` / `dv regress`。
手册说明：怎么加载、替换边界、adapter 怎么写、VIP 字段与限制。

---

## 2. 现状事实（已核实）

- **F1 组件登记**：`src/dvstack/components.yaml` 有 `lib.sram_model` / `lib.cell`（source、sha256 均 TBD）和 `vip.axi`（`filelist: hdl/vip/axi/axi.f`）；`src/dvstack/hdl/vip/` 下**只有 `README.md`**，`hdl/vip/axi/axi.f` 不存在。
- **F2 sync 的 vip 分支**：`flow/sync.py: fetch_components()`：`fl = PKG_DIR / entry["filelist"]`，文件不存在 → `FlowError("vip component {name}: filelist not found in package")`；存在则登记 `{"name","kind":"vip","version","path": fl.parent 相对 PKG_DIR,"filelist": fl.name}`，不拉取、不记 sha256；`write_lock()` 写 `[[component]]` name/kind/version/path/filelist(/sha256)。
- **F3 filelist 接缝**：`flow/filelist.py: component_filelists()` 对 `kind == "vip"` 用 `PKG_DIR` 作 base；`build_filelist()` 把 `# component <fl.name>` 段放在 **uvm_lib 之后、design 之前**；`rewrite_filelist()` 按 filelist 所在目录解析相对路径，支持 `+incdir+`/`+define+`/`-v`/`-y`，其它 `-`/`+` 选项原样透传。
- **F4 lint 现状**：`flow/lint.py: lint_structure()` 只扫 `tb/<dut>/**` 与 `tests/<dut>/**`；`import <x>_pkg::*` 若 `<x>` 不在 `duts` / `FRAMEWORK_PKGS`（`uvm`、`dvstack`）/ `ral/*.sv` 词干里 → **WARN**。`lint_filelists()` 只检查 **design** filelist（`lint_design_filelist`：禁止绝对路径与 `..`、路径必须存在、只允许 `+define+`/`-define`/`+incdir+`/`-v`/`-y`），组件 filelist 不受检。
- **F5 adapter**：`hdl/uvm_lib/vip/dvstack_vip_adapter.sv`：`extends uvm_subscriber #(VIP_TXN)`，`ap`（`uvm_analysis_port #(DV_TXN)`，build_phase 建），`write()` 调 hook `convert(VIP_TXN)`，`null` 不转发。接法：VIP 的 `ap` → `adapter.analysis_export`，`adapter.ap` → `sb.act_imp`。
- **F6 scoreboard**：`dvstack_scoreboard_base #(T)`：`write_exp` 入 `exp_q`，`write_act` 出队并同步 `compare()`；`report_phase` 对残留期望记 `UNMATCHED_EXP`。→ 期望与实际必须一一对应且同序。
- **F7 骨架约束**（`hdl/uvm_lib/README.md`）：test 只实现 `create_cfg/set_config/build_env/run_test_sequence`；`clk_rst_vif` 由基类在 `build_env()` 前从 config_db 取；env 的 `cfg` 由基类赋值；子组件 vif/cfg 走显式句柄；虚拟序列必须起在 `env.vseqr`；`tests/<dut>/{directed,random,c}/` 每文件恰好一个类。
- **F8 Verilator 限制**：固定 `+define+UVM_NO_DPI`；virtual interface 不能与 `null` 比较；`` `uvm_analysis_imp_decl `` 必须在 package scope；注释不能以 `Verilator` 开头；先声明后使用的参数化类需 `typedef class`；不用 `%f`。
- **F9 示例现状**：`examples/minimal` 的 DUT 是 `demo_reg_slave`（`wr/addr/wdata/rdata`，非 APB），`load = []`；`examples/ref_subsystem` 的 APB/AXI agent 都是自写，且 S3b 的 RAL adapter 绑定在 `refsub_apb_txn` 上；`examples/formal_minimal` 是自包含示例先例（`sim = "vcs"`）。
- **F10 打包与忽略**：`pyproject.toml` package-data `hdl/**/*` 覆盖 `hdl/vip/**`；`.gitignore` 忽略 `.tools/`、`build/`、`**/.dv/`、各 `*/results/`；`dv.lock` 是提交物。
- **F11 sync 副作用**：`sim = "verilator"` 时 `dv sync` 按 `toolchain.yaml` 下载 UVM 到 `.tools/verilator-uvm/`（需要网络；已忽略）。
- **F12 testplan 契约**：case 名 `<dut>_tp<nn>_<mm>_<kind>_<idx>`、case 文件存在且已登记、testlist 的 `test`/`tp` 已登记、coverage 名 `cg_<dut>_tp<nn>_<mm>[.<cp>]`。
- **F13 单测基线**：`cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"` 当前 258 个 OK；fixture 工厂 `tests/flowutil.py: make_repo()`。

---

## 3. 范围

**做**：`hdl/vip/apb/`、`hdl/vip/axi/` 两个 VIP + 登记；lint 放行组件包 + 组件 filelist 检查；
自包含示例 `examples/vip_minimal/`；`docs/vip_guide.md`；spec / reuse_guide / methodology / uvm_lib README / CONTEXT / 主计划 / 本计划 as-built；单测；收敛验证。

**不做**：见 T15。

---

## 4. 任务分解

### 任务 1　APB3 VIP（`src/dvstack/hdl/vip/apb/`）

- `dvstack_vip_apb_if.sv`：`interface dvstack_vip_apb_if`（`clk`、`rst_n`、`psel`、`penable`、`pwrite`、`paddr[31:0]`、`pwdata[31:0]`、`prdata[31:0]`、`pready`、`pslverr`）。
- `dvstack_vip_apb_pkg.sv`（`package dvstack_vip_apb_pkg`，只 import `uvm_pkg`）：
  `apb_txn`（`write/addr/wdata/rdata/slverr` + `convert2string`）、`apb_driver`（setup→access→等 `pready`→**写回 `rdata`/`slverr`**→撤回）、
  `apb_monitor`（`psel && penable && pready` 采一笔，`ap.write`）、`apb_sequencer`、`apb_agent`（`vif` + `is_active` 由 env 直接赋值；monitor 恒建，sqr/drv 仅 active）。
- `apb.f`：`dvstack_vip_apb_if.sv` + `dvstack_vip_apb_pkg.sv`（interface 在 package 之前）。`README.md`：用途、字段、限制。

### 任务 2　AXI4 VIP（`src/dvstack/hdl/vip/axi/`）

- `dvstack_vip_axi_if.sv`：固定位宽的 AXI4 interface（AW/W/B/AR/R，信号面见 T5）。
- `dvstack_vip_axi_pkg.sv`（`package dvstack_vip_axi_pkg`，只 import `uvm_pkg`）：
  - `axi_txn extends uvm_sequence_item`：`is_write`、`id[3:0]`、`addr[31:0]`、`len[7:0]`、`size[2:0]`、`burst[1:0]`、
    `data[]`（写：W 数据；读：读回数据）、`strb[]`、`resp`、`rresp[]`、`completed` + `wait_done()`、`convert2string()`；
  - `axi_master_driver extends uvm_driver #(axi_txn)`：`max_outstanding`；AW / W / AR 三个独立发送线程（各自消费队列，保证 W 顺序 = AW 顺序）；
    B / R 收集线程按 ID 匹配 pending item，填回 `data[]`/`rresp[]`/`resp` 后置 `completed` 并 `ap.write(t)`；
    主循环 `get_next_item → 等 pending < max_outstanding → 发出 → item_done()`；在 `negedge clk` 驱动；
  - `axi_slave_responder extends uvm_component`：内存模型 `mem[addr]`（按字，wstrb 掩码写）；
    AW/W 配对、B 响应、AR→R 拍（`INCR`/`FIXED`；`WRAP` → `SLVERR` 且不改内存；越界地址 → `SLVERR`）；
    `resp_latency`；`ap`（完成时发布）；backdoor API `write_word` / `read_word` / `fill`；
  - `axi_master_agent extends uvm_agent`（`vif`、`is_active`；active 时建 sqr + drv）、`axi_slave_agent extends uvm_agent`（`vif`、`is_active`；active 时建 responder）；
  - `axi_single_seq extends uvm_sequence #(axi_txn)`：发一笔并 `wait_done()`。
- `axi.f`：`dvstack_vip_axi_if.sv` + `dvstack_vip_axi_pkg.sv`。`README.md`：用途、字段、限制（位宽固定、无 passive monitor、无乱序）。

### 任务 3　组件登记

`src/dvstack/components.yaml`：`vip.axi` 的 `filelist` 落实为真实存在的 `hdl/vip/axi/axi.f`（version `0.1.0`），新增 `vip.apb`（`hdl/vip/apb/apb.f`，version `0.1.0`）；
`src/dvstack/hdl/vip/README.md` 改成现状描述。

### 任务 4　lint

- `flow/lint.py`：新增 `_component_pkgs(root)`（读 `dv.lock`，对每个 `[[component]]` 目录取 `*_pkg.sv` 词干；vip 用 `PKG_DIR`）；`lint_structure` 的 import 规则放行该集合；
  `lint_filelists(root, designs, components=None)` 对组件 filelist 复用 `lint_design_filelist(fl, fl.parent)`，错误前缀 `component <name>:`；
  `dv lint filelist` 与 `dv build` 都传入 lock 里的组件列表。design filelist 行为与文案不变。

### 任务 5　示例（`examples/vip_minimal/`，dut `vipdemo`）

- `dv.toml`：`duts = ["vipdemo"]`、`sim = "verilator"`、`[components] load = ["vip.apb", "vip.axi"]`、`[[design]] name = "vipdemo" path = "design"`。
- `design/rtl/vipdemo_top_dut.sv`（+ `design/filelists/vipdemo.dv.f`、`design/README.md`）：
  - APB3 从口寄存器：`0x00` ID（RO `0x5649_5044`）、`0x04` SCRATCH（RW）、`0x08` SRC、`0x0C` DST、`0x10` LEN（RW）、`0x14` CTRL（bit0 start，自清）、`0x18` STATUS（bit0 busy、bit1 done）；只读写 / 未映射 / 未对齐 → `pslverr`；
  - AXI4 从口：内部 RAM（`INCR`/`FIXED`、size ≤ 2、wstrb 掩码），响应按接受顺序，支持多笔 outstanding（队列深度 4），越界 → `SLVERR`；
  - AXI4 主口 copy engine：start 后从 `SRC` 读 `LEN` 个字（单笔 AR 突发）再写 `DST`（单笔 AW 突发 + W 拍），等 B 后置 `done`；`LEN=0` 直接 done。
- `tb/vipdemo/vipdemo_tb.f`、`tb/vipdemo/top/vipdemo_top.sv`（例化 `dvstack_clk_rst_if` + 三个 VIP interface + DUT；config_db 精确 scope `"uvm_test_top"` 下发 `clk_rst_vif` / `apb_vif` / `axi_s_vif` / `axi_m_vif`；`run_test()` 唯一处）、`tb/vipdemo/configs/cfg_default.yaml`。
- `tb/vipdemo/env/vipdemo_pkg.sv`：
  `vipdemo_txn`（DV 侧事务）、`vipdemo_apb_adapter` / `vipdemo_axi_adapter`（`dvstack_vip_adapter` 子类，实现 `convert()`）、
  `vipdemo_apb_sb` / `vipdemo_axi_sb`（`dvstack_scoreboard_base` 子类，影子模型 + `compare`/`item_str`）、
  `vipdemo_vseq`（`dvstack_base_sequence`：写 `exp_imp` 后在 VIP sequencer 上起 item 序列）、`vipdemo_cfg`、`vipdemo_env`（建 VIP agent + adapter + scoreboard，`connect_extra()` 接 `ap → analysis_export → sb.act_imp`）。
- `tests/vipdemo/directed/vipdemo_tp01_01_dir_01.sv`（APB：SCRATCH 写读、ID、只读写 / 未映射 → `pslverr`）。
- `tests/vipdemo/directed/vipdemo_tp02_01_dir_01.sv`（AXI master → DUT 从口：单拍 + 突发写、读回校验，`max_outstanding = 2`）。
- `tests/vipdemo/directed/vipdemo_tp03_01_dir_01.sv`（copy engine：slave VIP 内存预置 → APB 配置 → 等 done → 内存内容校验 + responder `ap` 比对）。
- `tests/vipdemo/random/vipdemo_tp03_02_rand_01.sv`（随机 SRC/DST/LEN）。
- `testplan/vipdemo_testplan.yaml`（F1 APB3 VIP 接入 / F2 AXI4 master VIP 发激励 / F3 AXI4 slave VIP 当内存，`coverage: []`）、`regress/testlists/vipdemo_smoke.yaml`、`dv.lock`（`dv sync` 产物，提交）、`README.md`。

### 任务 6　单测

- `tests/test_flow_sync.py`：vip 组件登记进 lock（kind/path/filelist/version，无 sha256）；filelist 不存在 → `FlowError`；未登记组件名 → `FlowError`。
- `tests/test_flow_filelist.py`：lock 里有 vip 组件时 `# component apb.f` 位于 `# uvm_lib` 与 `# design` 之间，路径为 package 内绝对路径且文件存在。
- `tests/test_flow_lint.py`：tb 里 import 已登记组件的包 → 无 warning；未登记 → 仍 warning；组件 filelist 含绝对路径 / `..` / 未知选项 / 不存在路径 → `dv lint filelist` 报错。
- 全量 `cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"` 绿。

### 任务 7　文档

- 新 `docs/vip_guide.md`：加载方式（`dv.toml → dv sync → dv build` 的 `# component` 段）、两个 VIP 的目录/字段/agent、adapter 写法、期望通路、
  master item 生命周期（`item_done` 立即返回 + `wait_done`）、slave 内存 backdoor API、限制（位宽固定、信号面、无 passive monitor、无乱序、WRAP → SLVERR）、排查清单。
- `docs/framework_spec.md`（§1/§2 的 `hdl/vip`、§4.2 `components.yaml`、§5.2 `dv.lock`、§7 段序、§9 `dv lint`、新增 §18 协议 VIP 接入、§11 changelog）、
  `docs/reuse_guide.md` §4（替换点改成与实现一致，并修正组件 filelist lint 的表述）、`docs/methodology.md` 两处 VIP 描述、
  `src/dvstack/hdl/uvm_lib/README.md`「接入三方 VIP」补 `vip.apb` / `vip.axi`、`.agent/CONTEXT.md`、`plan-verification-framework.md`（S3c ✅ + as-built）、本计划 §8 as-built。

### 任务 8　收敛验证

示例：`dv sync → dv lint → dv testplan check → dv build → dv run(逐 case) → dv regress`。
回归：`examples/ref_subsystem` 的 `dv lint` / `dv regress --cov` / `dv gate` 数字与 S3b as-built 一致（12/12、coverage PASS、gate PASS）。
全量单测。逐条核对 §5，记录数字与偏差。

---

## 5. 验收

| # | 验收项 | 判定 |
|---|---|---|
| A1 | `dv sync` 把 `vip.apb` / `vip.axi` 写进 `dv.lock`（`kind = "vip"`、path/filelist/version 正确、无 sha256），不拉取任何文件 | 实跑 + 单测 |
| A2 | `dv build` 的 `files.f` 有两个 `# component *.f` 段，位于 `# uvm_lib` 与 `# design` 之间，路径为 package 内绝对路径 | 实跑 + 单测 |
| A3 | `dv run -t vipdemo_tp01_01_dir_01`（APB）PASS，`DV_RESULT` 正常，`compared > 0`、`mismatches = 0` | 实跑 |
| A4 | `dv run -t vipdemo_tp02_01_dir_01`（AXI master 发激励，含 `max_outstanding = 2`）PASS | 实跑 |
| A5 | `dv run -t vipdemo_tp03_01_dir_01` / `vipdemo_tp03_02_rand_01`（AXI slave 当内存 + copy engine）PASS，内存内容校验通过 | 实跑 |
| A6 | `dv regress`（`vipdemo_smoke`）全 job ok；`dv lint` / `dv testplan check` 无新增 warning / error | 实跑 |
| A7 | 组件 filelist 违规（绝对路径、`..`、未知选项、路径不存在）被 `dv lint filelist` 拦住；未登记的 VIP 包 import 仍告警 | 单测 |
| A8 | ref_subsystem 未受影响：`dv lint` OK、`dv regress --cov` 12/12 ok、`dv gate` PASS（waiver 0、warning 0） | 实跑 |
| A9 | 全量单测绿；`docs/vip_guide.md` 覆盖加载、替换边界、adapter、master item 生命周期、slave 内存 API、限制 | 实跑 + 人工核对 |

---

## 6. 风险与回退

| # | 风险 | 应对 |
|---|---|---|
| R1 | Verilator 编译 VIP（interface 与 package 顺序、`virtual interface` 句柄、队列/动态数组）出问题 | 任务 1/2 完成后先 `verilator --lint-only` 最小验证，再接示例 |
| R2 | AXI master driver 的流水线（AW/W/AR 独立线程 + 按 ID 收集 B/R）在 Verilator 下时序/竞争问题 | 全部在 `negedge clk` 驱动、`posedge clk` 采样；先用 `max_outstanding = 1` 跑通，再开 2 |
| R3 | 示例 DUT（AXI4 从口 RAM + copy engine 主口）协议写错导致 VIP 看起来像坏 | DUT 按 APB3/AXI4 规范写；先用 dir case 定位，必要时用 responder/driver 的 `ap` 打印实际事务 |
| R4 | slave responder 内存与 DUT 期望的地址/大小端不一致 | 统一按字（4 字节）小端、wstrb 掩码；示例只发 size=2 |
| R5 | 示例 `dv sync` 需要下载 UVM（网络） | 不可用时从 `examples/ref_subsystem/.tools/` 复制到本地验证（`.tools/` 已 gitignore，不提交） |
| R6 | lint 放行规则过宽 | 只从 `dv.lock` 的 `[[component]]` 目录取 `*_pkg.sv` 词干且文件必须存在；未登记组件不生效 |
| R7 | 新增组件 filelist lint 影响既有仓库 | 今天所有示例的组件都是新加的；单测覆盖 design filelist 行为不变 |

---

## 7. 实施顺序

任务 1（APB VIP + 最小编译验证）→ 任务 2（AXI VIP + 最小编译验证）→ 3 → 4 → 5（先跑通 APB case，再 AXI master case，最后 copy engine case）→ 6 → 7 → 8。
VIP 与示例是唯一有运行期不确定性的环节，先做最小可跑验证再铺开文档与单测。

---

## 8. as-built

**状态：任务 1–8 全部完成，未提交**（提交等用户明确要求）。

### 8.1 落地清单

| 任务 | 产物 |
|---|---|
| 1 APB3 VIP | `src/dvstack/hdl/vip/apb/{dvstack_vip_apb_if.sv,dvstack_vip_apb_pkg.sv,apb.f,README.md}` |
| 2 AXI4 VIP | `src/dvstack/hdl/vip/axi/{dvstack_vip_axi_if.sv,dvstack_vip_axi_pkg.sv,axi.f,README.md}` |
| 3 组件登记 | `src/dvstack/components.yaml`（`vip.apb` / `vip.axi`，`kind: vip`，version `0.1.0`）；`src/dvstack/hdl/vip/README.md` 改为现状描述 |
| 4 lint | `flow/lint.py`：`lock_components()` / `component_dir()` / `component_pkgs()`；`lint_structure` 的 import 规则放行已加载组件包；`lint_filelists(root, designs, components=None)` 增加组件 filelist 检查 |
| 5 示例 | `examples/vip_minimal/`（dut `vipdemo`）：`dv.toml`、`design/{filelists/vipdemo.dv.f,rtl/*.sv,README.md}`、`tb/vipdemo/{vipdemo_tb.f,wrappers/,top/,env/,configs/cfg_default.yaml}`、`tests/vipdemo/{directed,random}/`（4 个 case）、`testplan/vipdemo_testplan.yaml`、`regress/testlists/vipdemo_smoke.yaml`、`dv.lock`、`README.md` |
| 6 单测 | `tests/test_flow_sync.py`（+2）、`tests/test_flow_filelist.py`（+2）、`tests/test_flow_lint.py`（+8）；全量 270 个 OK |
| 7 文档 | 新 `docs/vip_guide.md`；`docs/framework_spec.md`（§1/§2/§4.2/§4.3/§5.2/§6/§9/§17.4 + 新增 §18 + §11 变更记录）；`docs/reuse_guide.md` §4；`docs/methodology.md` 两处 VIP 描述；`src/dvstack/hdl/uvm_lib/README.md`「接入三方 VIP」；`.agent/CONTEXT.md`；主计划 S3c ✅ + as-built |
| 8 收敛验证 | 见 §8.3 |

### 8.2 与计划的偏差

- **示例 DUT 拆成 4 个文件**（`vipdemo_apb_regs.sv` / `vipdemo_axi_ram.sv` / `vipdemo_axi_copy.sv` / `vipdemo_dut.sv`），不是计划里的单个 `vipdemo_top_dut.sv`；config_db key 用 `apb_vif` / `vip_m_vif` / `vip_s_vif`。
- **lint 函数命名**：`component_pkgs` / `component_dir` / `lock_components`（计划写 `_component_pkgs`），行为与计划一致。
- **VIP 内部不用 `wait(<带函数调用的表达式>)`**：`axi_master_driver` 的 `main_loop` / `wait_idle` 改成 `@(posedge vif.clk)` 轮询——Verilator 会一直卡在当前时刻（tp02 曾 600 s 超时、sim.log 为空）。
- **示例虚拟序列按方向分批**：scoreboard 是 in-order FIFO，读写混在同一批时读可能先完成导致配错（tp02 曾 2 处 mismatch），改为只把同方向的相邻 AXI 事务合成一批。
- **copy engine 的 STATUS 轮询只检查 `slverr`**：busy/done 由实时状态决定，scoreboard 不比 `rdata`。

### 8.3 验收核对

| # | 结果 |
|---|---|
| A1 | ✅ `dv.lock` 两个 `[[component]]`：`kind = "vip"`、version `0.1.0`、`path = hdl/vip/{apb,axi}`、`filelist = {apb,axi}.f`、无 sha256；`dv sync` 不拉取任何文件（单测 `test_vip_component_in_lock` / `test_vip_filelist_missing_in_package`） |
| A2 | ✅ `build/vipdemo/cfg_default/files.f`：`# uvm` → `# uvm_lib` → `# component apb.f` → `# component axi.f` → `# design vipdemo` → `# tb` → `# tests`，组件路径为 package 内绝对路径（单测 `test_component_section_between_uvm_lib_and_design`） |
| A3 | ✅ `vipdemo_tp01_01_dir_01` PASS，`compared=18 mismatches=0 uvm_errors=0` |
| A4 | ✅ `vipdemo_tp02_01_dir_01` PASS（`max_outstanding = 2`），`compared=13 mismatches=0` |
| A5 | ✅ `vipdemo_tp03_01_dir_01`（`compared=13`）与 `vipdemo_tp03_02_rand_01`（seed 1/2/3：`compared=9/12/12`）全 PASS，mismatches 0 |
| A6 | ✅ `dv regress`（`vipdemo_smoke`）6/6 ok、0 bad；`dv lint` / `dv lint filelist` / `dv testplan check` 全 OK |
| A7 | ✅ 单测：组件 filelist 的绝对路径 / `..` / 未知选项 / 不存在路径 / filelist 缺失各被拦；未登记的 VIP 包 import 仍 WARN（`test_unloaded_component_pkg_import_warns`） |
| A8 | ✅ ref_subsystem 未受影响：`dv lint` / `dv lint filelist` OK、`dv regress --cov` 12/12 ok、coverage PASS（line 100.0 / toggle 68.7 / branch 98.15 / expr 95.28，gaps 0、unregistered 0）、formal 3/3 ok、`dv gate` PASS（waiver 0、warning 0） |
| A9 | ✅ 全量单测 270 个全绿；`docs/vip_guide.md` 覆盖加载、替换边界、adapter、master item 生命周期、slave 内存 API、限制、排查清单 |

### 8.4 未做（记录用）

AXI passive monitor / 协议检查器 / 跨 ID 乱序响应；VCS 后端验证；S11 SoC 级复用集成（届时用 tb 侧 `dvstack_monitor_base`）。
