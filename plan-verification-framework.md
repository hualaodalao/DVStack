# H1 验证方法学框架 — 实施计划（供 Review）

> 状态：待 review ｜ 生成：2026-12-02 ｜ 类型：create-plan
> 目标仓库：`verif-framework/`（新建独立验证仓库，**占位路径，待确认**）
> 技术栈：UVM 主干 + C/SystemC 辅助 case + Python 流程编排
> 复用层级：subsystem 级 + SoC 级

---

## 0. 待确认决策（review 重点）

| # | 决策点 | 当前假设 | 影响 |
|---|---|---|---|
| D1 | 仓库实际路径 | `DvStack/`（当前工作目录），pip 包 `dvstack`，CLI `dv` | 已定；用户仓库由 `dv init` 生成，不拷贝 framework |
| D2 | 参考样板是否绑定真实 RTL | **参数化行为级 DUT**（AXI/TileLink + 寄存器），不绑定 workerbee/foragerbee | Chisel 对接不在范围：RTL 以 design 仓库契约（`filelists/<repo>.dv.f` + `deps.yaml`）导入 `.dv/designs/` |
| D3 | 仿真器签核中枢 | VCS/Verdi 唯一签核，Verilator 仅冒烟 | 本机无 VCS，bootstrap 用 Verilator 5.050 跑通流程 |
| D4 | formal 工具档位 | 当前 SymbiYosys（本机 sby 0.71），商业 FPV（JasperGold/VC Formal）后续接入 toolchain `formal` 组 | S9 property 写法据此取舍 |

---

## 1. 目标与范围

建立一套**可复用**的验证构建框架，覆盖完整链路：

```
testplan → testcase → testbench → regression → coverage → formal → review → signoff
```

交付物含：目录规划、VIP/lib/cell/RTL/testbench/testcase 的管理体系与流程、Python 脚本与运行方式、review 流程、验证 signoff 流程，以及一个**参数化参考 subsystem 环境**作为复用样板。

**不在本计划范围**：修改任何 RTL（workerbee/foragerbee/queen/honeycomb）；真实芯片的签核执行本身（框架只提供流程与门禁）。

---

## 2. 技术栈与依据

| 层 | 选型 | 依据（见调研报告） |
|---|---|---|
| 主干 testbench | UVM 1.2 / IEEE 1800.2 + VCS | 团队既有技能；大型工业签核事实标准 [4][5] |
| 辅助 case | C（DPI-C golden + 自检查 C 测试）、SystemC/TLM（仅性能建模） | C 测试可复用到 FPGA/硅后 [37]；gem5↔RTL 无维护中直连桥 [38] |
| 流程编排 | Python（build/run + 回归 + 覆盖率 + 门禁） | Python 最划算位置是回归编排而非重写 testbench [5] |
| Chisel 对接 | 平铺端口 SV wrapper + 信号映射表 | BlackBox 不支持 SV interface；LEC 需 15000+ 手动匹配 [7][8][9] |
| 覆盖率签核 | VCS/Verdi 唯一中枢 + UCIS | 跨仿真器覆盖率不原生合并 [39][40] |
| formal | SymbiYosys（immediate assertion）+ 商业 FPV 预留 | 完整并发 SVA 需 Tabby CAD；单 PE formal + 阵列仿真 [29][30][32] |
| RISC-V 核（SoC） | riscv-dv + Spike lockstep + RISCOF | 开源三件套成熟，VCS 已验证 [33][34][35][36] |

> 引用编号对应 `DEEP_RESEARCH_H1_verification_workflow.md` 的 Bibliography。

---

## 3. 仓库模型（两层，详见 `docs/framework_spec.md`）

**framework（本仓库，pip wheel）**：流程与约束，不含 DUT/RTL。`src/dvstack/` 含 `cli.py`/`init.py`、`toolchain.yaml`、`components.yaml`、`hdl/{uvm_lib,vip,rtl_wrap}/`、`templates/{project,design}/`；根目录只放 `docs/`、`skills/`、`tests/`、`.agent/`（skills/ 已落地：S13）。

**user repo（`dv init` 生成）**：验证执行。

```
<user_repo>/
├── dv.toml / dv.lock          # 钉 framework 版本、选组件、登记 design 仓库
├── testplan/
├── tb/<dut>/{top,wrappers,configs,agents,env}/   # tb/soc/ 同结构
├── tests/<dut>/{directed,random,c,formal}/
├── c_cases/<dut>/{common,golden,selftest}/
├── formal/
├── regress/testlists/          # results/ gitignore
├── build/ coverage/ .dv/      # 产物 gitignore；.dv/designs/ 为导入的 design 仓库
└── Makefile                   # 薄封装转调 dv
```

**design 仓库契约**（design 团队遵守，dv 侧 `dv lint filelist` 复查）：`filelists/<repo>.dv.f`（可含 define，路径相对仓库根，无外部 `-f`/`-pvalue`）+ 可选 `deps.yaml`；design 内部目录/lint/cdc 不规定。

**管理体系约定**：
- **framework**：semver 发布，HDL 与 Python 同包；变更走 review。
- **user repo**：零拷贝 framework 内容；tb/tests/c_cases 按 DUT 分目录，testcase 以 testplan ID 命名。
- **design / lib**：manifest 锁版本，`dv sync` 导入，`dv.lock` 保证 CI 可复现。

---

## 4. Story 总览与依赖图

| ID | 标题 | 依赖 | 覆盖需求 |
|---|---|---|---|
| S1 | 仓库骨架与目录/命名规范 ✅ | — | 1 |
| S2 | 方法学总纲与 testplan/testcase 模板 ✅ | S1 | 2,9 |
| S3 | UVM 强约束骨架（hdl/uvm_lib）✅ | S1 | 3 |
| S3b | 寄存器模型（外部生成的 uvm_reg 接入）✅ | S3,S6 | 3 |
| S3c | 协议 VIP 导入与加载 ✅ | S1,S6 | 3 |
| S4 | RTL 导入契约与 wrapper 模板 ✅ | S1 | 1,3 |
| S5 | C/SystemC 辅助 case 集成 ✅ | S3 | 4 |
| S6 | Python 构建/运行流程 ✅ | S3,S4 | 5 |
| S7 | Python 回归引擎 ✅ | S6 | 5 |
| S8 | 覆盖率收敛与签核中枢 ✅ | S7,S2 | 6 |
| S9 | Formal 流程集成 ✅ | S4 | 7 |
| S10 | 参数化参考 subsystem 环境 ✅ | S3,S4,S5,S6,S7,S8 | 8,2,3,5,6 |
| S11 | SoC 级复用集成 ✅ | S10,S5 | 8,4 |
| S12 | Review 与 signoff 门禁流程 ✅ | S8,S9,S7,S2 | 9,10,6 |
| S13 | Agent skills（`skills/`）✅ | S1,S2,S3,S5,S6,S7,S8,S9,S11,S12 | 1,2 |

```mermaid
flowchart TD
  S1[S1 骨架/规范] --> S2[S2 方法学/testplan]
  S1 --> S3[S3 UVM 强约束骨架]
  S1 --> S3c[S3c 协议 VIP 导入]
  S1 --> S4[S4 RTL 包装/映射]
  S3 --> S5[S5 C/SystemC 辅助]
  S3 --> S6[S6 Python build/run]
  S4 --> S6
  S6 --> S3b[S3b RAL]
  S3 --> S3b
  S4 --> S9[S9 Formal 流程]
  S6 --> S7[S7 回归引擎]
  S7 --> S8[S8 覆盖率签核]
  S2 --> S8
  S3 --> S10[S10 参考 subsystem]
  S4 --> S10
  S5 --> S10
  S6 --> S10
  S7 --> S10
  S8 --> S10
  S10 --> S11[S11 SoC 复用]
  S5 --> S11
  S8 --> S12[S12 Review/Signoff]
  S9 --> S12
  S7 --> S12
  S2 --> S12
```

---

## 5. 需求覆盖矩阵

需求用例编号：1 目录/管理体系 · 2 testplan→testcase 方法学 · 3 UVM testbench · 4 C/SystemC 辅助 · 5 Python 流程 · 6 coverage 签核 · 7 formal · 8 两级复用 · 9 review · 10 signoff

| 用例 | 覆盖 story |
|---|---|
| 1 目录/管理体系 | S1, S4 |
| 2 testplan→testcase | S2, S10 |
| 3 UVM testbench | S3, S4, S10 |
| 4 C/SystemC 辅助 | S5, S11 |
| 5 Python 流程 | S6, S7, S10 |
| 6 coverage 签核 | S8, S10, S12 |
| 7 formal | S9 |
| 8 两级复用 | S10, S11 |
| 9 review | S2, S12 |
| 10 signoff | S12 |

每个用例至少被一个 story 覆盖；每个 story 任务数 ≤ 6，满足 `fits-one-run`。

---

## 6. Story 明细

### S1 仓库骨架与目录/命名规范 ✅ 已完成
- **目标**：framework 骨架 + user repo 脚手架 + 版本注册表 + design 契约。
- **任务**：① 目录骨架与 pyproject（package data 含 hdl/templates/yaml）；② `dv --version` / `dv init`；③ `toolchain.yaml` / `components.yaml`；④ `templates/project`；⑤ `templates/design`；⑥ `docs/framework_spec.md` + `.agent/CONTEXT.md`。
- **验收边界**：干净 venv 装 wheel 后 `dv --version`、`dv init` 生成 spec §3 全部目录；单测 4/4 通过。
- **技术要点**：所有随包内容在 `src/dvstack/`；不设全局缓存；bootstrap 用 Verilator 5.050。
- **依赖**：无。计划：`.agent/plan-s1-repo-skeleton.md`。

### S2 方法学总纲与 testplan/testcase 规范 ✅ 已完成
- **目标**：方法学文档 + 机器可读 testplan（YAML 真源）+ testcase 规范 + review checklist。
- **任务**：① `docs/methodology.md`；② testplan 模板 + schema + `dv testplan check` / `dv testplan md`；③ `docs/testcase_guide.md` + 四类 case 骨架；④ `docs/review_checklist.md`。
- **验收边界**：`dv init` 后 `dv testplan check` 直接通过；重复 ID / case 缺失 / 孤儿 / coverage 名错 / config 缺失 / testlist 引用错 各被抓到；`dv testplan md` 渲染表含统计；单测 18/18。
- **技术要点**：testplan YAML 为唯一真源，Markdown 为派生视图不提交；covergroup 命名 `cg_<dut>_tp<nn>_<mm>` 供 S8 对账；testlist 带 `tp` 回指。
- **依赖**：S1。计划：`.agent/plan-s2-methodology-testplan.md`。

### S3 UVM 强约束骨架（hdl/uvm_lib）✅ 已完成
- **目标**：用户 tb 只能通过 hook 扩展，流程（phase、reset、objection、report、`DV_RESULT` 行）由基类固化；RAL 与协议 VIP 导入拆到 S3b/S3c。
- **任务**：① spike（Verilator + verilator/uvm go/no-go）；② `dvstack_pkg`（plusargs、metrics 静态类）+ cfg_base；③ base_test / base_env / base_sequence / virtual_sequencer；④ agent_base + driver/monitor/sequencer 基类（active/passive）；⑤ scoreboard_base / coverage_base / vip_adapter / clk_rst_if；⑥ `examples/minimal/` 最小示例 + `dv init` tb 脚手架；⑦ README + spec §6 as-built。
- **验收边界**：`examples/minimal/run_verilator.sh` 在 Verilator 上输出 `DV_RESULT: ... STATUS=PASS`（directed + random），注错用例 `STATUS=FAIL` 且退出码非 0、写 result yaml；`dv init` 产物在骨架上可编译可运行；单测通过。
- **技术要点**：Verilator 固定 `+define+UVM_NO_DPI`（DPI 路径只在 VCS 验证）；不用 `final`（Verilator 不支持），hook 封闭靠 fail-loud + `dv lint`（S6）；功能覆盖率只在 VCS 采集；cfg/vif 显式句柄传递，config_db 只做 top→test 的 vif 分发。
- **依赖**：S1。计划：`.agent/plan-s3-uvm-skeleton.md`；spike：`.agent/spike-verilator-uvm.md`。

### S3b 寄存器模型（外部生成的 uvm_reg 接入）✅ 已完成
- **目标**：把外部工具生成好的 uvm_reg 模型接进骨架，case 直接用模型读写寄存器。
- **任务**：① 模型来源与目录约定；② `dvstack_ral_base`（建模型 / adapter / 连接，hook 只留 mapping）；③ frontdoor 响应通路与 backdoor 开关；④ 示例 DUT 补寄存器模型与 case。
- **验收边界**：示例里 `ral.write/read` 与 scoreboard 比对通过。
- **技术要点**：backdoor 仅 VCS；frontdoor 走总线 agent 的 sequencer。
- **依赖**：S3, S6。
- **as-built**：范围按用户确认收窄——**dv 不编译寄存器描述**（`.rdl` 留仓库只作文档、不进 toolchain），只读入外部工具生成的 `uvm_reg` 包，
  因此不限定生成器（peakrdl-uvm / IP-XACT 导出都行）。落地：`flow/filelist.py` 在 design 之后插入 `ral/*.sv` 段（按文件名排序，无目录则 files.f 不变）；
  `uvm_lib/ral/dvstack_ral_base.sv`（build/connect 装配固化 + `set_map_endianness()` 工具）与 `dvstack_reg_adapter_base.sv`（`provides_responses=0`，用户只写 `create_txn`/`fill_op`）；
  后端契约 `hdl_backdoor_supported`（Verilator false → `+define+DVSTACK_NO_HDL_BACKDOOR`，`backdoor=1` 在 connect_phase fatal）；
  `dv lint` 放行 `ral/*.sv` 的包名。三个运行期要点：driver 必须把响应写回 `req`；不能 `disable_auto_item_recording()`（frontdoor 会挂死）；
  peakrdl-uvm 生成的 `UVM_NO_ENDIAN` map 在 1800.2 下必须补字节序，否则寄存器全塌到同一地址。
  结果：`examples/ref_subsystem` 的 `TP-refsub-05.01`（P0）PASS、smoke 回归 12 job 全 ok、coverage PASS、formal 3/3 ok、`dv gate` PASS 零 waiver、
  单测 258 个全绿、backdoor 守卫负向验证为 fatal。手册 `docs/ral_guide.md`；计划 `.agent/plan-s3b-ral.md`（as-built）。

### S3c 协议 VIP 导入与加载 ✅ 已完成
- **目标**：三方 VIP（AXI/APB/UHCI 等）可按组件登记、按需加载，经 `dvstack_vip_adapter` 接入骨架。
- **任务**：① `hdl/vip/<name>/` 目录与 `components.yaml` `kind: vip` 登记格式（filelist、version、依赖）；② `dv.toml [components].load` 加载后 filelist 自动挂接；③ VIP 版本锁定进 dv.lock；④ 一条协议 VIP 的接入示例（env 例化 + adapter）。
- **验收边界**：`dv init` 仓库 load 一个 VIP 后 `dv build` 可编译，monitor 事务经 adapter 进 scoreboard。
- **技术要点**：骨架只约束接入方式（显式 cfg 句柄、adapter convert），不规定 VIP 内部结构。
- **依赖**：S1, S6。
- **as-built**：范围按用户确认收窄为**框架自带最小 VIP**（不引入三方 VIP），两个协议：`vip.apb`（APB3 master）与 `vip.axi`（AXI4 master 发激励 + slave 当内存）。
  落地：`src/dvstack/hdl/vip/{apb,axi}/`（interface + package + `<proto>.f` + README，**只依赖 `uvm_pkg`**）；`components.yaml` 登记 `kind: vip`、filelist 为 package 内路径；
  `dv sync` 只校验 filelist 存在并写 `dv.lock`（`kind`/`version`/`path` 相对包目录/`filelist`，不拉取、不记 sha256）；`dv build` 在 uvm_lib 之后、design 之前生成 `# component <filelist 名>` 段；
  `flow/lint.py` 新增 `lock_components()` / `component_pkgs()` / `component_dir()`（`import <x>_pkg` 放行已加载组件目录下的 `*_pkg.sv`，未加载仍 WARN），
  `lint_filelists()` 增加组件 filelist 检查（复用 design 规则，错误前缀 `component <name>:`）。
  VIP 机制：APB driver 在 access 握手把 `rdata`/`slverr` 写回 item；AXI master 请求发出后立即 `item_done()`、响应异步填回并置 `completed`（序列 `wait_done()`、`max_outstanding` 控制并发、B/R 按 ID 配对），
  AXI slave 是内存模型（`mem_base`/`mem_size`/`resp_latency` + backdoor `write_word`/`read_word`/`fill`，越界与 `WRAP` 回 `SLVERR` 且不改内存）；两者都在事务完成时发 `ap`。
  限制：位宽固定（APB 32/32、AXI ID 4 / 地址 32 / 数据 32）、AXI 信号面最小、无 passive monitor（`active=0` 时 agent 不建子组件）、无跨 ID 乱序、无协议检查器。
  坑：Verilator 下 `wait(<带函数调用的表达式>)` 会一直卡在当前时刻，VIP 内部一律用 `@(posedge clk)` 轮询；scoreboard 是 in-order FIFO，多笔在途时只能把同方向的相邻事务合成一批。
  结果：新增自包含示例 `examples/vip_minimal/`（dut `vipdemo`：APB3 master → 寄存器、AXI4 master → 从口 RAM、AXI4 slave → 主口 copy engine）——
  `dv lint` / `dv lint filelist` / `dv testplan check` 全 OK，4 个 case 全 PASS（compared 18 / 13 / 13 / 9，mismatches 0），`dv regress`（`vipdemo_smoke`）6/6 ok；
  `examples/ref_subsystem` 未受影响（`dv lint` OK、`dv regress --cov` 12/12 ok、coverage PASS、formal 3/3 ok、`dv gate` PASS 零 waiver）；单测 270 个全绿。
  手册 `docs/vip_guide.md`；计划 `.agent/plan-s3c-vip.md`（as-built）。

### S4 RTL 导入契约与 wrapper 模板 ✅ 已完成
- **目标**：design 仓库契约落地 + 平铺端口 wrapper 模板。
- **任务**：① design 契约骨架与 `deps.yaml` 递归导入规则（S1/S6 已落地）；② `dv lint filelist` 三条规则（S6 已落地）；③ `<dut>_wrap.sv` / bind 模板与示例；④ 接入指南。
- **验收边界**：`examples/minimal` 用 wrapper 接入 DUT 后 `dv lint` / `dv lint filelist` / `dv build` / `dv run` / `dv regress` 全绿且行为不变；参数链 `cfg_narrow`（`-GDEPTH=4`）改到 DUT；bind 断言正例不触发、负向触发且退出码非 0；`dv init` 脚手架端到端 PASS。计划：`.agent/plan-s4-rtl-wrap.md`（as-built）。
- **技术要点**：不做 Chisel 对接；design 内部目录/lint/cdc 不规定；define 允许在 design filelist；if 模板以 `templates/tb/if.sv.tmpl` 为唯一真源；Verilator 编译固定加 `--assert`；`dv init` 只渲染 `tb/<dut>/wrappers/README.md`。
- **依赖**：S1。

### S5 C/SystemC 辅助 case 集成 ✅ 已完成
- **目标**：DPI-C golden + 自检查 C 测试机制。
- **任务**：① DPI-C import/export 模板与编译挂接；② C golden 骨架；③ 自检查 C 框架（状态寄存器回报）；④ SystemC/TLM 桥接说明；⑤ 示例。
- **验收边界**：C golden 经 DPI 挂 scoreboard；一个自检查 C case 跑通并回报 pass/fail。**已在 Verilator 上验证**：`examples/minimal` 的 `demo_tp01_05_c_01` 输出 `DV_RESULT … STATUS=PASS` 且 `result.yaml` 的 `c_status: 1`（scoreboard `compared=2`，golden 参与比对）；golden 期望改错、C 回报 FAIL、C 完全不回报三种负向都是 FAIL、退出码 1；`dv lint` C1–C6 与"c case 必须有 selftest 入口"各被负向抓到；改 C 源码或头文件触发重编、不改则 `build: up to date`；不带 `c_cases/<dut>` 的仓库 `files.f` 不变。**VCS 未验证。**
- **技术要点**：C 测试可复用到 FPGA/硅后 [37]；SystemC 仅性能建模 [38]。
- **依赖**：S3。计划：`.agent/plan-s5-c-aux.md`（as-built）；spike：`.agent/spike-verilator-dpi-c.md`。
- **as-built**：原计划的"DPI export 模块"**不成立**——Verilator 5.050 不支持带时序的 `export "DPI-C" task`，且 package 级 DPI import 即使不调用也强制链接、class 级 import 是语法错误，所以 uvm_lib 不能持有 DPI import。
  改为"C 线程 + SV 轮询桥"：C 测试跑在 pthread 里，`dv_write32`/`dv_read32` 投请求后阻塞，SV 桥每拍 poll 并用用户 hook 完成耗时事务；DPI import 放在 `dv build` 生成的 `dvstack_c_ctrl_pkg.sv`（+ bind 注册句柄 + dispatch 分发表）。
  自检查结论只认 `dv_status()`，由 `dvstack_metrics::c_status` 折进 PASS/FAIL，`flow/run.py` 另做一道独立强制 FAIL；`c` case 走"被动 agent + 桥写 `sb.exp_imp`"双轨。
  C 源走编译命令行不进 `files.f`、源与头都进 stamp；lint C1–C6 + 反向规则；`dv init` 渲染 `c_cases/<dut>/README.md`；示例新增 `TP-demo-01.05` 并重跑 regress/coverage/gate（smoke 4→5 job 全 ok，coverage 与 gate 结论不变）。平台层用 pthread，Windows/MSVC 不支持；SystemC/TLM 只写说明不实现。手册 `docs/c_case_guide.md`。

### S6 Python 构建/运行流程 ✅ 已完成
- **目标**：build/run + 仿真器抽象。
- **任务**：① Python CLI + 配置加载；② 仿真器后端抽象（VCS 主、Verilator 冒烟）；③ filelist/编译/seed/波形/日志；④ 与 uvm_lib/rtl_wrap 挂接；⑤ 示例。
- **验收边界**：`examples/minimal` 经 `dv sync → lint → build → run` 在 Verilator 跑通（PASS/FAIL 与退出码一致、增量编译、`--wave` 出波形）；`dv init` 新仓库同样端到端跑通；define 冲突与 lint 负向阻断 build；单测通过。**VCS backend 命令已实现但本机未验证。**
- **技术要点**：合并绝对路径 filelist 顺序固定（uvm → uvm_lib → components → design → tb → tests）；`[[design]]` 支持本地 `path`；`dv sync` 按 toolchain 拉 verilator/uvm 并校验 sha256；增量靠 `.build_stamp`；波形由 build 生成的 bind 模块 + `+DV_WAVE` 控制（本机落 VCD）；`dv lint` 6 条规则 ERROR 阻断 build。
- **依赖**：S3, S4。计划：`.agent/plan-s6-flow.md`（as-built）。

### S7 Python 回归引擎 ✅ 已完成
- **目标**：testlist + 并行调度 + triage。
- **任务**：① testlist YAML schema；② runner（并行/重试/seed sweep）；③ 结果库 + 失败聚类；④ triage/报告；⑤ CI 入口。
- **验收边界**：一条命令跑回归集，产出 pass/fail + 失败聚类报告。**已在 Verilator 上验证**：`examples/minimal` smoke 4 job 全 PASS（退出码 0）；负向 case 退出码 1 并聚类；`--jobs 1` 与 `--jobs 4` 结论一致；`--only-failed` / `--wave-on-fail` / `--junit` / `expect: fail` 均验证。**VCS 未验证。**
- **技术要点**：Python 用于回归编排而非重写 testbench [5]；`flow/run.py` 拆出 `simulate()` 供回归复用；产物自包含在 `regress/results/<run_id>/`。
- **依赖**：S6。计划：`.agent/plan-s7-regress.md`（as-built）。

### S8 覆盖率收敛与签核中枢 ✅ 已完成
- **目标**：覆盖率合并 + testplan 关联 + 签核阈值。
- **任务**：① 覆盖率收集配置；② 合并或分仿真器收敛+testplan 汇总；③ 覆盖率→testplan 关联与缺口；④ 签核阈值 + 报告；⑤ 对接 VCS/Verdi。
- **验收边界**：回归后产出覆盖率报告并关联 testplan，阈值可配置。**已在 Verilator 上验证**：`examples/minimal` 的 `dv regress --cov` 4 个 job 都落 `coverage.dat`（PASS / `$fatal` / `final`+`_exit` 三条退出路径都验证）；`dv coverage` 产出 `merged.dat` + `scoped.dat` + `coverage.info` + `annotate/` + `summary.json` + `report.md`；dv 的 code 数字与 `verilator_coverage --report summary scoped.dat` 逐项一致；阈值调高/调低分别得到退出码 1/0；改坏 covergroup 出现缺口并阻断；未登记点只 warn。**VCS 未实现**（`dv coverage` 明确报"未实现覆盖率收敛"）。
- **技术要点**：跨仿真器覆盖率不原生合并，需 UCIS 自研或分开收敛 [39][40]。
- **依赖**：S7, S2。
- **as-built**：只实现 Verilator 路径，**UCIS 与 VCS/urg 收敛不实现**（本机无 VCS/urg/Verdi，与 S9 商业 FPV 同策略），改为 toolchain 可选 `coverage` 组 + `Backend` 覆盖率契约（VCS 报"未实现"）。
  采集与收敛分离：`dv build|run|regress --cov`（默认关闭，不带时路径与 S6/S7 一致）落 per-run 原生 `coverage.dat`（dv 只读不改写），
  `dv coverage` 合并 → scope 过滤（`coverage/<dut>.yaml`，默认只 design，UVM 永远排除）→ code 统计 → testplan 双向对账（登记无数据=缺口阻断、有数据未登记=warn）→ 阈值判定。
  dv 自己解析/合并 `.dat`（`verilator_coverage` 的 `--report` 不能按文件过滤），同时产出工具原生产物 `merged.dat`（全量）/ `scoped.dat`（签核子集）/ `coverage.info` / `annotate/`，
  换商业工具后 db merge 与查阅由工具完成、dv 只补 testplan 对应。waiver 留给 S12。手册 `docs/coverage_guide.md`；计划 `.agent/plan-s8-coverage.md`（as-built）。

### S9 Formal 流程集成 ✅ 已完成
- **目标**：property 库 + 开源/商业 flow。
- **任务**：① property 模板（immediate + SVA）；② SymbiYosys .sby + 脚本；③ 商业 FPV 挂接说明；④ 连接性/死锁/仲裁 property 示例；⑤ 结果汇入回归报告。
- **验收边界**：一个连接性/死锁 property 跑出 proof 或 CEX。
- **技术要点**：完整并发 SVA 需 Tabby CAD（含 Verific）；单 PE formal + 阵列仿真 [29][30][32]。
- **依赖**：S4。
- **as-built**：`dv formal`（sby 0.71 + yosys 0.71 + z3 5.4.1）已实现并本机验证；用户只写 property + `formal/<dut>.yaml`；
  白盒观测用 `expose` + 生成的 harness（yosys 不支持 `bind`，层次引用会空真通过）；判定区分 `proved` / `bounded_pass` / `cex`；
  结果**不并入 `dv regress`**，独立 `formal/results/<run_id>/` 报告，聚合留给 S12（与原任务⑤的偏差见 `.agent/plan-s9-formal.md`）。
  商业 FPV 仍只占位。示例：`examples/formal_minimal/`（自包含 sync-FIFO）与 `examples/minimal` 的两条 formal case；手册 `docs/formal_guide.md`。

### S10 参数化参考 subsystem 环境 ✅ 已完成
- **目标**：全链路复用样板。
- **任务**：① 参数化行为级 DUT（AXI/TileLink + 寄存器）；② 参考 testplan + env；③ directed/random/C case 样例；④ 经 flow/regress 跑通 + 覆盖率；⑤ 复用指南。
- **验收边界**：参考 subsystem 端到端跑通 testplan→case→regression→coverage。
- **技术要点**：行为级 DUT 避免触碰真实 RTL；演示分层混合（UVM 收敛 + C golden + formal 连接性）。
- **依赖**：S3, S4, S5, S6, S7, S8。
- **as-built**：`examples/ref_subsystem/`（dut `refsub`）——APB3 配置通道 + AXI4 数据通道（8 深 FIFO）的行为级 DUT，
  11 个 case（dir / rand / c / formal，含一条负向），语义真源 `design/README.md`。用户确认的两处取舍：配置通道用 **APB3**（不是 AXI4-Lite）、
  数据通道要 **outstanding + 多 ID + 跨 ID 乱序**（不做读 beat 级交织、不做写响应乱序）。并发做法：driver 入 mailbox 即返回、
  AW/W/AR 三线程；完成通知由 scoreboard 投 `cfg.done_mbx`；monitor 写侧按全局 AW 顺序、读侧按 per-ID 重组；scoreboard 写侧按 AW 顺序配对、
  读侧按 `rid` 配对、数据用单一 expected FIFO 按 R beat 到达顺序消费；并发 case 只发安全流量，满/空/错误/flush 留给串行定向 case。
  框架侧唯一改动：`Backend.seed_args(seed)`（此前用户 `$urandom` 不随 `--seed` 变化）+ 两条单测。
  结果：smoke 回归 11 job 全 ok；coverage line 100 / toggle 68.7 / branch 98.15 / expr 95.28、functional 28/28、gaps 0；
  formal 3 case 全 ok（AXI 性质 depth 10，depth 20 在 z3 上超时）；`dv gate` PASS 零 waiver。复用手册 `docs/reuse_guide.md`；
  计划 `.agent/plan-s10-reference-subsystem.md`（as-built）。

### S11 SoC 级复用集成 ✅
- **目标**：被动 agent + 软件驱动场景。
- **任务**：① SoC env 模板（被动 monitor + 自检查 C 双轨）；② 中断/DMA 描述符/多主一致性场景；③ 软件驱动 harness 复用；④ SoC testplan + 联合 scoreboard。
- **验收边界**：SoC 模板跑一个自检查 C 场景（中断/DMA）+ 被动 monitor 联合检查。**已验证**：`examples/soc_minimal`（dut `socdemo`）3 个正向 c case 全 PASS（描述符链 compared 117 / 中断 73 且 `irq_seen=1 irq_exp=1` / 多主一致性 175，mismatches 全 0、`c_status=1`），负向写冲突 case FAIL 且退出码 1，`dv regress` 3/3 ok；`dv lint` / `dv lint filelist` / `dv testplan check` 全 OK；单测 278 项全绿；ref_subsystem（12/12、coverage PASS、formal 3/3、gate PASS 零 waiver）、vip_minimal（6/6）、minimal（5/5）未受影响。
- **技术要点**：按接口决定软件/SV 归属；纯 BFM 回放掩盖软件 bug [37]；RISC-V 核接 riscv-dv+Spike [33][36]。
- **依赖**：S10, S5。
- **as-built**：框架侧只加两处最小面——`uvm_lib/checker/dvstack_checker_base.sv`（act-only 检查基类，被动观测没有序列写期望，不能用 in-order 的 `dvstack_scoreboard_base`）与 `c_cases/_shared/` 约定（`flow/csrc.py` + lint C7 禁止在此定义 `_main` 入口；仅当 `c_cases/<dut>` 存在时参与编译）。形态：激励全部来自自检查 C 测试（经桥走 MMIO），中断一律 C 侧轮询状态寄存器，观测点走 DUT 顶层输出端口，多种观测统一成一种事务进同一个 `act_imp`，期望由观测推演（影子寄存器 + 影子存储 + 描述符链状态机 + IRQ 计数），收尾一致性由 case 调 `final_check()`（tb 侧不得覆盖 `report_phase`）。不引入 CPU/ISA 模型、不做多 dut 仓库、不做 SoC 级 formal/coverage/gate 数字。手册 `docs/soc_guide.md`；计划 `.agent/plan-s11-soc-reuse.md`（as-built，含偏差表）。

### S12 Review 与 signoff 门禁流程 ✅
- **目标**：四项门禁 + waiver + 报告。
- **任务**：① review 流程（复用 S2 checklist）；② signoff gate 脚本（覆盖率+回归+formal+review）；③ waiver 流程与记录；④ signoff 报告模板；⑤ CI 门禁。
- **验收边界**：gate 脚本检查四项并产出签核报告，未达标阻断。**已验证**：`dv gate` 在 `examples/minimal` 上四项判定（regress/coverage/formal 各 waived + review pass）→ verdict PASS、退出码 0、产出 `summary.json` + `report.md` + `history.jsonl`；缺 coverage run、testlist 改动后未重跑、waiver 过期三种失败各被抓住并阻断（临时改动已还原、sha256 核对一致）；被读取的三份 `summary.json` 与 testplan 判定前后 sha256 不变；单测 `tests/test_gate.py` 26 项 + 全量 232 项全绿。
- **技术要点**：waiver 可追溯（记录人/批准人/原因/到期，过期即阻断），避免覆盖率缺口被静默忽略；数据源缺失与 testlist 陈旧不可 waiver。
- **依赖**：S8, S9, S7, S2。
- **as-built**：`src/dvstack/gate/`（settings / checks / runner / result / report）+ `dv gate [--dut --tier --regress --formal --coverage --list]`；纯检查器，只读已有产物不重跑；判定比三个 run 的顶层 verdict 更严（P0/P1 testpoint 至少一个 ok job、P0/P1 coverage 条目全命中、formal case 必须都在 run 里、`bounded_pass`/`unknown` 需显式 `expect` 或 waiver）；formal summary 加性新增 `expect_explicit`；`signoff/<dut>.yaml` 管 `tier`/`gates`/`waivers`；`dv init` 渲染 `signoff/README.md`，`gitignore.tmpl` 补 `formal/results/` 与 `signoff/results/`；手册 `docs/gate_guide.md`；计划 `.agent/plan-s12-gate.md`（as-built，含偏差表）。

### S13 Agent skills（`skills/`）✅
- **目标**：让 coding agent 在 user repo 里不读 framework 源码也能按约束干活——跑对命令、写对 tb/case、写对 testplan、失败时能定位根因。
- **任务**：① `skills/README.md`（索引、安装、硬约束与执法者对照表、术语对照）；② `dvstack-flow`；③ `dvstack-tb`；④ `dvstack-testplan`；⑤ `dvstack-debug` + 只读波形探针；⑥ 机械校验单测；⑦ 文档同步。
- **验收边界**：skill 文本全英文、引用与命令名可机械校验、内容与实际行为一致（走查）。**已验证**：`tests/test_skills.py` 8 项 + `tests/test_wave_probe.py` 17 项全绿，全量单测 303 项全绿；`examples/soc_minimal` 走查 `dv lint` / `dv lint filelist` / `dv testplan check` 全 OK、`dv regress` 3/3 ok；负向 case `socdemo_tp02_02_c_01` FAIL 退出码 1、`mismatches=8`，用探针在 t=1085 取到冲突写 `addr=0x040 wdata=0xe0000000`（checker 在 t=1095 报错）。
- **技术要点**：4 个 skill 按触发条件分（跑命令 / 写 HDL / 定计划 / 查失败），flow 与 debug 边界互不重叠；内容派生 docs 并标来源，不搬全文；debug 只定位不改代码（改 tb 转 `dvstack-tb`，改 RTL 另走 plan 审批）；波形探针只读，FSDB 走 `fsdb2vcd` 按需转换而非自解析私有格式，FST/GHW 需可选 `pywellen`（未实现，明确报缺依赖）。
- **依赖**：S1, S2, S3, S5, S6, S7, S8, S9, S11, S12（派生既有手册与已验证行为，不改 framework 代码）。
- **as-built**：根目录 `skills/`（不随 wheel），4 个 skill 各含 `SKILL.md` + `references/`（共 15 个 reference），`dvstack-debug/scripts/wave_probe.py`；新增 `tests/test_skills.py`、`tests/test_wave_probe.py`；spec §1/§2/§11 与 CONTEXT 同步。实测坑三条：`dv run --wave` **间歇性**启动即 SIGABRT（带波形 6/20 崩、不带 0/6；抬栈软上限到 64 MB 无效，崩溃报告统一签名 `malloc_zone_error` / `free_list_checksum_botch` 落在 `uvm_coreservice_t::get`，属上游 Verilator 5.050 堆破坏，那条栈告警是幌子——曾误判为栈不足并改过 `flow/run.py`，取证后完全撤销，framework 零 diff）、VCD 头 `1ps` 但时间戳与 UVM ns 时刻同尺度、向量名带位宽后缀。未做项：FST/GHW 的 pywellen 直读、FsdbReader 直读 backend（服务器上落地）、`dv skills install` 子命令、`--wave` 崩溃的根治（升级 Verilator 或缩小 dump 层次，需另立计划）。计划 `.agent/plan-s13-skills.md`（含 as-built 与偏差）。

---

## 7. 执行顺序与里程碑

| 里程碑 | 包含 story | 产出 |
|---|---|---|
| M1 骨架与方法学 | S1, S2 | 目录树 + 规范 + testplan 模板 |
| M2 基础库与包装 | S3, S3b, S3c, S4 | UVM 强约束骨架 + RAL + VIP 导入 + RTL 包装/映射 |
| M3 流程与 formal | S5, S6, S7, S9 | C 辅助 + build/run + 回归 + formal |
| M4 覆盖率签核 | S8 | UCIS 合并 + testplan 关联 + 阈值 |
| M5 复用样板 | S10 | 参数化 subsystem 全链路跑通 |
| M6 SoC 与门禁 | S11, S12, S13 | SoC 模板 + review/signoff gate + agent skills |

拓扑序：S1 → S2/S3/S4/S3c → S5/S9/S6 → S3b → S7 → S8 → S10 → S11/S12 → S13。

---

## 8. 附：机器可读 JSON

```json
{
  "feature": "H1 可复用验证方法学框架（UVM 主干 + C/SystemC 辅助 + Python 流程，subsystem/SoC 两级）",
  "source": "conversation（用户 2026-12-02 需求；无 requirements 文件）",
  "codebase": "DvStack/（framework 公共仓库，pip 包 dvstack；user repo 由 dv init 生成）",
  "stories": [
    {"id":"S1","title":"framework 骨架、user repo 脚手架与版本注册表","covers":[1],"tasks":["git init + 目录骨架，所有随包内容放 src/dvstack/，pyproject package data 含 hdl/templates/yaml","dv --version / dv init（按 layout.yaml 生成 tb/tests/c_cases/testplan/regress 目录并渲染 dv.toml/Makefile/.gitignore/CONTEXT.md）","toolchain.yaml（仿真器/波形/Python/可选 formal）与 components.yaml（lib 需拉取、vip 随包）","templates/project 脚手架 + templates/design 契约骨架（filelists/<repo>.dv.f + deps.yaml）","docs/framework_spec.md（已定义/已实现/已验证三档）与 .agent/CONTEXT.md"],"executionFit":"fits-one-run","demoBoundary":"干净 venv 装 wheel 后 dv --version 与 dv init 正常；单测通过","scopeNotes":"纯骨架+规范，无运行逻辑。","blockedBy":[],"techGuidance":"两层模型：framework 不含 DUT/RTL，user repo 零拷贝 framework；design 以 filelists/<repo>.dv.f 契约导入；不设全局缓存；bootstrap 用 Verilator 5.050。"},
    {"id":"S2","title":"方法学总纲与 testplan/testcase 规范","covers":[2,9],"tasks":["docs/methodology.md（验证层级、两级复用、分层混合、追溯链、回归 tier、签核门禁概览）","testplan YAML schema（feature→testpoint，priority/method/cases/coverage/configs/status）+ 模板 + dv testplan check / dv testplan md","docs/testcase_guide.md + dir/rand/c/formal case 骨架","docs/review_checklist.md（testplan/env/code 三类）"],"executionFit":"fits-one-run","demoBoundary":"dv init 后 dv testplan check 通过；七类错误各被抓到；dv testplan md 渲染含统计","scopeNotes":"YAML 为真源，Markdown 为派生视图。","blockedBy":["S1"],"techGuidance":"covergroup 命名 cg_<dut>_tp<nn>_<mm> 供 S8 对账；testlist 带 tp 回指；checklist 供 S12 复用。"},
    {"id":"S3","title":"UVM 强约束骨架（hdl/uvm_lib）","covers":[3],"tasks":["spike：Verilator 5.050 + verilator/uvm 跑通 factory/config_db/sequence/analysis/randomize","dvstack_pkg（plusargs 工具、metrics 静态类）+ dvstack_cfg_base","base_test/base_env/base_sequence/virtual_sequencer：流程固化 + hook","参数化 agent 基类（driver/monitor/sequencer，active/passive）","scoreboard/coverage 基类、vip_adapter、clk_rst_if","examples/minimal 最小示例 + dv init tb 脚手架","README（复用边界、hook 签名、禁止项、Verilator 限制）与 spec §6 as-built"],"executionFit":"fits-one-run","demoBoundary":"examples/minimal 在 Verilator 输出 DV_RESULT PASS（directed+random），注错 FAIL 退出码非 0；dv init 产物可编译可运行","scopeNotes":"只做骨架与接入接口；RAL 拆到 S3b，协议 VIP 导入拆到 S3c。","blockedBy":["S1"],"techGuidance":"Verilator 固定 UVM_NO_DPI；不用 final（不支持），封闭靠 fail-loud + dv lint；功能覆盖率仅 VCS；cfg/vif 显式句柄，config_db 只做 top→test vif 分发。"},
    {"id":"S3b","title":"寄存器模型（外部生成的 uvm_reg 接入）","covers":[3],"tasks":["模型来源与目录约定（dv 只读入 ral/*.sv，不编译 .rdl）","dvstack_ral_base（建模型/adapter/连接，hook 只留 mapping）+ dvstack_reg_adapter_base","frontdoor 响应通路与 backdoor 后端开关","示例 DUT 补寄存器模型与 case"],"executionFit":"fits-one-run","demoBoundary":"示例里 ral.write/read 与 scoreboard 比对通过","scopeNotes":"不引入 SystemRDL 编译器，不限定生成器。","blockedBy":["S3","S6"],"techGuidance":"backdoor 仅 VCS；frontdoor 走总线 agent 的 sequencer。"},
    {"id":"S3c","title":"协议 VIP 导入与加载","covers":[3],"tasks":["hdl/vip/<name>/ 目录与 components.yaml kind: vip 登记格式","dv.toml [components].load 后 filelist 自动挂接","VIP 版本锁定进 dv.lock","一条协议 VIP 的接入示例（env 例化 + dvstack_vip_adapter）"],"executionFit":"fits-one-run","demoBoundary":"dv init 仓库 load 一个 VIP 后 dv build 可编译，monitor 事务经 adapter 进 scoreboard","scopeNotes":"只约束接入方式，不规定 VIP 内部结构。","blockedBy":["S1","S6"],"techGuidance":"三方 agent cfg 用显式句柄；tx 类型不同时经 adapter convert() 进 scoreboard。"},
    {"id":"S4","title":"RTL 导入契约与 wrapper 模板","covers":[1,3],"tasks":["design 仓库契约骨架（filelists/<repo>.dv.f + 可选 deps.yaml）与递归导入规则","dv lint filelist 三条规则（相对路径/无外部 -f 与 -pvalue/define 冲突检查）","<dut>_wrap.sv / <dut>_if.sv / bind 模板与示例","design→dv 接入指南"],"executionFit":"fits-one-run","demoBoundary":"一个示例 design 仓库通过 dv lint filelist；wrapper 模板渲染后可编译","scopeNotes":"不做 Chisel 对接；不规定 design 内部目录/lint/cdc。","blockedBy":["S1"],"techGuidance":"RTL 以 design 仓库契约导入 .dv/designs/，define 允许在 design filelist；平铺端口 wrapper 由用户按模板写。"},
    {"id":"S5","title":"C/SystemC 辅助 case 集成（DPI-C golden + 自检查 C 测试）","covers":[4],"tasks":["DPI-C import/export 模板与编译挂接","C golden model 骨架（供 scoreboard 比对）","自检查 C 测试框架（经状态寄存器回报 pass/fail）","SystemC/TLM 可选桥接说明（性能建模用，不做签核）","提供一个 C golden + 一个自检查 C case 示例"],"executionFit":"fits-one-run","demoBoundary":"C golden 经 DPI 挂到 scoreboard；一个自检查 C case 可跑并回报 pass/fail","scopeNotes":"辅助 case 机制，单一关注点。","blockedBy":["S3"],"techGuidance":"C 测试保持可复用到 FPGA/硅后（调研报告 [37]）；gem5↔RTL 无维护中直连桥，SystemC 仅性能建模 [38]。"},
    {"id":"S6","title":"Python 构建/运行流程（仿真器抽象 + build/run）","covers":[5],"tasks":["Python CLI（sync/lint/build/run/wave 子命令）与配置加载","仿真器后端抽象（VCS 主签核、Verilator 冒烟）","合并 filelist/编译管理、seed/波形开关、日志与运行产物目录","与 uvm_lib/rtl_wrap 的编译挂接","examples/minimal 切到 dv 流程并端到端验证"],"executionFit":"fits-one-run","demoBoundary":"examples/minimal 与 dv init 新仓库经 dv sync→lint→build→run 在 Verilator 输出 DV_RESULT PASS/FAIL，退出码一致；VCS backend 未验证","scopeNotes":"构建/运行层，不含回归调度。","blockedBy":["S3","S4"],"techGuidance":"合并绝对路径 filelist 顺序固定；[[design]] 支持本地 path；dv sync 拉 verilator/uvm 并校验 sha256；增量靠 .build_stamp；波形由 build 生成的 bind 模块 + +DV_WAVE 控制；dv lint ERROR 阻断 build。"},
    {"id":"S7","title":"Python 回归引擎（testlist + 并行调度 + triage）","covers":[5],"tasks":["testlist YAML schema（case/seed/迭代/标签）","回归 runner（并行、重试、seed sweep）","结果库（JSON/SQLite）与失败聚类","triage/回归报告生成","CI 挂接入口"],"executionFit":"fits-one-run","demoBoundary":"一条命令跑一个回归集，产出 pass/fail + 失败聚类报告（已在 Verilator 验证）","scopeNotes":"回归调度层，单一关注点。","blockedBy":["S6"],"techGuidance":"Python 最划算的位置是回归编排而非重写 testbench（调研报告 [5]）。"},
    {"id":"S8","title":"覆盖率收敛与签核中枢（UCIS + testplan 关联）","covers":[6],"tasks":["覆盖率收集配置（code+functional）","UCIS 合并或分仿真器收敛+testplan 层汇总","覆盖率→testplan 关联与缺口分析","签核阈值配置与覆盖率报告生成","对接 VCS/Verdi 单一签核中枢"],"executionFit":"fits-one-run","demoBoundary":"回归后产出覆盖率报告并关联 testplan，签核阈值可配置","scopeNotes":"覆盖率层，单一关注点。","blockedBy":["S7","S2"],"techGuidance":"跨仿真器覆盖率不原生合并，需 UCIS 自研转换或分开收敛（调研报告 [39][40]）；签核唯一中枢=VCS/Verdi。"},
    {"id":"S9","title":"Formal 流程集成（property 库 + 开源/商业 flow）","covers":[7],"tasks":["property 模板（immediate assertion + SVA）","SymbiYosys .sby 配置与运行脚本","商业 FPV（JasperGold/VC Formal）挂接说明","连接性/死锁/仲裁公平性 property 示例","formal 结果（proof/CEX）汇入回归报告"],"executionFit":"fits-one-run","demoBoundary":"一个连接性/死锁 property 经 formal 流程跑出 proof 或 CEX","scopeNotes":"formal 流程层，单一关注点。","blockedBy":["S4"],"techGuidance":"开源 SymbiYosys 完整并发 SVA 需商业 Tabby CAD（含 Verific），纯开源主要 immediate assertion（调研报告 [29]）；数据通路单 PE formal + 阵列仿真 [30][32]。"},
    {"id":"S10","title":"参数化参考 subsystem 环境（全链路复用样板）","covers":[8,2,3,5,6],"tasks":["参数化行为级 DUT 模型（AXI/TileLink + 寄存器，不绑定真实 RTL）","参考 testplan + 用 uvm_lib/vip 搭 env","directed + constrained-random + C case 样例","经 flow/regress 跑通并产出覆盖率","编写复用指南（如何换 DUT 接口复制此环境）"],"executionFit":"fits-one-run","demoBoundary":"参考 subsystem 端到端跑通 testplan→case→regression→coverage，作为复用样板","scopeNotes":"一个完整但参数化的样板环境，边界清晰。","blockedBy":["S3","S4","S5","S6","S7","S8"],"techGuidance":"用行为级 DUT 而非真实 RTL，避免触碰 workerbee/foragerbee RTL；演示分层混合（UVM 收敛 + C golden + formal 连接性）。"},
    {"id":"S11","title":"SoC 级复用集成（被动 agent + 软件驱动场景）","covers":[8,4],"tasks":["SoC env 模板（被动 UVM monitor + 自检查 C 测试双轨）","中断/DMA 描述符链/多主一致性场景模板","软件驱动测试 harness 复用（C 测试可上 FPGA/硅后）","SoC 级 testplan 模板与 scoreboard 联合检查"],"executionFit":"fits-one-run","demoBoundary":"SoC 模板能跑一个自检查 C 场景（中断/DMA）+ 被动 monitor 联合检查","scopeNotes":"SoC 集成层，复用 S10/S5 机制。","blockedBy":["S10","S5"],"techGuidance":"按接口而非按测试决定软件或 SV 序列归属；纯 BFM 回放会掩盖编译软件 bug（调研报告 [37]）；RISC-V 核可接 riscv-dv+Spike lockstep [33][36]。"},
    {"id":"S12","title":"Review 与 signoff 门禁流程","covers":[9,10,6],"tasks":["testplan review 与 env/code review 流程（复用 S2 checklist）","signoff gate 脚本（覆盖率阈值 + 回归全过 + formal 闭合 + review 完成）","waiver/豁免流程与记录","signoff 报告模板","门禁接入 CI（未达标阻断签核）"],"executionFit":"fits-one-run","demoBoundary":"signoff gate 脚本检查覆盖率/回归/formal/review 四项并产出签核报告","scopeNotes":"流程门禁层，聚合前序产物。","blockedBy":["S8","S9","S7","S2"],"techGuidance":"四项门禁对应调研报告分层签核；waiver 需可追溯，避免覆盖率缺口被静默忽略。"},
    {"id":"S13","title":"Agent skills（skills/，含只读波形探针）","covers":[1,2],"tasks":["skills/README.md：索引、安装方式、硬约束与执法者对照表、术语对照","dvstack-flow：11 个子命令、产物路径、退出码、工具/配置/编译期排错","dvstack-tb：hook-only 铁律、hook 签名、Verilator 限制、VIP/RAL/C 桥/SoC 接入","dvstack-testplan：ID 契约、testlist schema、登记流程、七类评审","dvstack-debug：log→波形→RTL 定位流程 + scripts/wave_probe.py 只读探针","tests/test_skills.py 与 tests/test_wave_probe.py 机械校验","spec/CONTEXT/主计划同步"],"executionFit":"fits-one-run","demoBoundary":"skill 文本全英文且引用/命令名可机械校验；在 examples/soc_minimal 走查命令与 debug 定位流程，负向 case 的冲突地址能从波形取出","scopeNotes":"只加 skills/ 与两个测试文件，不改 framework 代码与已验证行为；不随 wheel 打包；不新增 dv 子命令。","blockedBy":["S1","S2","S3","S5","S6","S7","S8","S9","S11","S12"],"techGuidance":"内容派生 docs 并标来源，不搬全文；flow 管命令/编译/产物，debug 管运行期失败定位且只定位不改代码；FSDB 经 fsdb2vcd 按需转换（不自解析私有格式），FST/GHW 需可选 pywellen；探针只读，中间文件只写临时目录。"}
  ]
}
```
