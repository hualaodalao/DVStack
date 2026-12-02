# S3 UVM 强约束骨架（hdl/uvm_lib）— 实施计划（供 Review）

> 状态：**已完成（as-built）** ｜ 日期：2026-12-02
> 规范：`docs/framework_spec.md` §6（落地后细化 hook 签名与指标约定）
> 依赖：S1、S2（case 模板已引用 `dvstack_base_test` 与三个 hook）

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 影响 |
|---|---|---|---|---|
| T1 | 验证载体 | **Verilator 5.050 + `verilator/uvm` fork（UVM 1800.2）**；先做 spike，跑通 factory/config_db/sequence/analysis/covergroup 五项再写骨架 | 只写代码不验证，等 VCS | **spike 结论 GO**（`.agent/spike-verilator-uvm.md`）：factory/config_db（含通配/层级）/sequence/analysis/randomize 通过；`final` 方法不支持；covergroup 不采集；DPI 路径不可用，固定 `UVM_NO_DPI` |
| T2 | 范围 | **只做骨架**：base_test / base_env / base_sequence / virtual_sequencer / scoreboard_base / coverage_base / agent_base / clk_rst / top 模板 + **三方 VIP 接入接口** | 主计划 S3 含 RAL + 协议 VIP | **已定**：RAL → S3b，只支持 SystemRDL；协议 VIP 导入 → 独立 story，骨架只留接口（§2.3） |
| T3 | hook 封闭机制 | **修订**：不用 `final`（Verilator 不支持）。基类 phase 流程 fail-loud：`build_env()` 未赋 `env` → build_phase 立即 `UVM_FATAL`；结构封闭由 `dv lint`（S6）检查"不覆盖 phase 方法" | `final` 方法 | 本机只能靠 lint 兜底；VCS 上可选加 `final`（用 `ifdef` 不做，保持两套路径同源） |
| T4 | 跨组件指标 | **已定（用户确认）**：`dvstack_pkg` 内静态类 `dvstack_metrics`（error/mismatch 计数），scoreboard 计 mismatch，base_test 据此判 PASS/FAIL | config_db 传句柄 | 静态类。理由：指标是"一次仿真一个总结果"，无需隔离；config_db 漏接会导致 mismatch 不计数而误判 PASS。cfg 对象**不走 config_db**：test 建好后 `env.cfg = cfg`、agent/sequence 从父组件取——漏传立即 fatal，而 config_db 漏配只静默得到默认值（**as-built**；spike 第 10 项证实 `UVM_NO_DPI` 下 config_db 通配/层级查找本身可用，显式句柄是 fail-loud 的选择而非仿真器限制） |

---

## 2.3 三方 VIP 接入接口（导入与加载流程在 S3c）

- **目录与登记**：三方 VIP 放 `hdl/vip/<name>/`（随包）或任意路径，`components.yaml` 登记 `kind: vip`、`filelist`、`version`；用户 `dv.toml [components].load` 加载后由 flow 自动进 filelist。
- **骨架侧接口**：env 的 `create_components()` 直接例化三方 agent；其 cfg 用显式句柄赋值，active/passive 由三方 cfg 字段决定；`dvstack_scoreboard_base` 的 analysis_imp 为泛型 `T`，三方 tx 类型通过 `dvstack_vip_adapter #(VIP_TXN, DV_TXN)`（`uvm_subscriber` 子类，hook `convert()`）转换后入 scoreboard。
- 本 story 交付 `dvstack_vip_adapter.sv` + README "接入三方 VIP" 小节；具体导入与加载由 S3c 实现。

---

## 1. 目标

1. 用户 tb 只能通过 hook 扩展，流程（phase、reset、objection、report、结果行）由基类固化。
2. `dv init` 生成的 case 模板在骨架上**可编译、可运行**，输出 `DV_RESULT` 行。
3. 提供最小示例（行为级寄存器 DUT + env + 1 directed + 1 random）在 Verilator 上端到端 PASS，作为 S6 flow 的首个验证对象。

---

## 2. hdl/uvm_lib 内容

```
hdl/uvm_lib/
├── uvm_lib.f                        # filelist
├── dvstack_pkg.sv                   # 全局：metrics 静态类、plusarg 读取工具、DV_RESULT 输出
├── base/
│   ├── dvstack_cfg_base.sv          # cfg 对象基类：从 +DV_CFG/+DV_* 读，is_active 等
│   ├── dvstack_base_test.sv         # build_phase/run_phase/final_phase 封死；hook: build_env/set_config/run_test_sequence
│   ├── dvstack_base_env.sv          # hook: create_components/connect_extra；持有 vseqr
│   ├── dvstack_base_sequence.sv     # hook: body()；pre_start 做 reset 等待
│   └── dvstack_virtual_sequencer.sv
├── agent/
│   ├── dvstack_agent_base.sv        # active/passive；hook: create_driver/create_monitor/sequencer 参数化 REQ/RSP
│   ├── dvstack_driver_base.sv       # 参数化 REQ，hook: drive_item()
│   ├── dvstack_monitor_base.sv      # 参数化 T，hook: observe()，analysis port
│   └── dvstack_sequencer.sv         # uvm_sequencer #(REQ,RSP) 封装
├── scoreboard/dvstack_scoreboard_base.sv   # 两个 analysis_imp + expected queue；hook: compare(); mismatch → metrics
├── coverage/dvstack_coverage_base.sv       # uvm_subscriber #(T)；hook: sample()；covergroup 命名约定 cg_<dut>_tp<nn>_<mm>
├── tb/                              # （as-built 调整）top 模板改为 dv init 产物：templates/tb/{if,pkg,top,filelist}.tmpl → tb/<dut>/
├── clk_rst/dvstack_clk_rst_if.sv   # 周期/复位长度由 +DV_CLK_NS/+DV_RST_NS 传入
├── uvm_lib.f                        # 路径相对 hdl/uvm_lib/；dv build 生成绝对路径合并 filelist
└── README.md                        # 复用什么 vs 自己写什么、hook 签名、plusarg 约定、禁止项、Verilator 限制、三方 VIP 接入
```

### 2.1 base_test 固化流程（as-built）

```
build_phase          : cfg = create_cfg() → cfg.load()（读 +DV_TEST/+DV_CFG/+DV_SEED）→ set_config() → build_env()
                       → env == null 则 UVM_FATAL → env.cfg = cfg → config_db 精确 scope 取 clk_rst_vif
start_of_simulation  : 按 cfg.seed 重播种全部组件（可复现）
run_phase            : raise objection → 等 rst_n（cfg.wait_rst）→ run_test_sequence() → drain_time → drop
report_phase         : STATUS = (UVM_ERROR/FATAL==0 && metrics.mismatches==0) ? PASS : FAIL
                       打印 "DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<status>"
                       +DV_RESULT_FILE 指定路径时写 yaml；FAIL 则 $fatal(1)
```

### 2.2 硬约束清单（写入 README，`dv lint` S6 检查）

1. test/env/sequence/agent/scoreboard/coverage 必须继承对应 `dvstack_*` 基类
2. 不覆盖 phase 方法，只实现 hook；不直接 `uvm_root`/`run_test()`/`$finish`
3. 不在 tb 里写字面量 plusarg/宏；参数经 cfg 对象
4. sequence 经 `env.vseqr` 启动；agent 的 active/passive 由 cfg 决定
5. covergroup 命名 `cg_<dut>_tp<nn>_<mm>`；功能覆盖率只在 VCS 采集（Verilator 不采集）
6. cfg / vif 用显式句柄传递；config_db 只用于 top → test 的 vif 分发（scope 固定 `"uvm_test_top"`，key 精确名 `clk_rst_vif` / `vif`）。理由是 fail-loud，不是仿真器限制（spike 第 10 项：`UVM_NO_DPI` 下通配/层级查找可用）

---

## 3. 任务

| # | 任务 | 产出 |
|---|---|---|
| ⓪ | **spike（go/no-go）** | clone `verilator/uvm`，用 Verilator 5.050 编译运行一个 hello-world UVM test：factory override、config_db、sequence、analysis port、covergroup（`--coverage`）、`final` 方法语法；记录结果到 `.agent/spike-verilator-uvm.md` |
| ① | `dvstack_pkg` + cfg_base | metrics 静态类、plusarg 工具、结果输出 |
| ② | base_test / base_env / base_sequence / virtual_sequencer | 流程封死 + 三 hook |
| ③ | agent_base + driver/monitor/sequencer 基类 | 参数化、active/passive |
| ④ | scoreboard_base / coverage_base / clk_rst_if / top 模板 | |
| ⑤ | 最小示例 `examples/minimal/` | 行为级寄存器 DUT、env（继承骨架）、directed + random case、`run_verilator.sh`；S2 的 case 模板同步到真实 hook 签名 |
| ⑥ | 验证与文档 | 示例 PASS 且打印 `DV_RESULT`；故意注错（scoreboard mismatch / `UVM_ERROR`）判 FAIL；spec §6 细化；主计划 S3 标完成、新增 S3b |

---

## 4. 验收

- [x] spike 报告：五项能力 + `final` 语法在 Verilator 上有结论（`.agent/spike-verilator-uvm.md`：五项 PASS；`final` 不支持 → T3 修订；covergroup 不采集 → 覆盖率仅 VCS；第 10 项：config_db 通配/层级可用）
- [x] `examples/minimal/run_verilator.sh demo_tp01_01_dir_01 1` 输出 `DV_RESULT: TEST=demo_tp01_01_dir_01 CONFIG=cfg_example SEED=1 STATUS=PASS`；`demo_tp01_01_rand_01 7` PASS 且 `N_WRITES=6` 生效（compared=6）
- [x] 注错（`demo_tp01_02_dir_01`，`inject_error`）后 `STATUS=FAIL`，退出码 1，`regress/results/<test>/result.yaml` 写出
- [x] `dv init` 的 case 模板与骨架 hook 签名一致，编译通过：新增 `templates/tb/` 四个脚手架模板，`dv init --dut foo` 产物编译运行输出 `DV_RESULT ... STATUS=PASS`
- [x] `uvm_lib.f` 可被 S6 直接引用（路径相对 `hdl/uvm_lib/`，flow 生成绝对路径合并 filelist）；README 含复用边界、hook 签名、plusarg 约定、禁止项、Verilator 限制、三方 VIP 接入
- [x] spec §6 更新为 as-built；主计划 S3 标完成、新增 S3b（RAL，仅 SystemRDL）与 S3c（协议 VIP 导入）

---

## 5. 已定事项

- T2：RAL → S3b（只支持 SystemRDL）；协议 VIP 导入 → S3c，骨架留三方 VIP 接入接口
- T4：静态类 `dvstack_metrics`；cfg 对象显式句柄传递（不走 config_db）
- examples 放 framework 仓库 `examples/minimal/`（不随 wheel 打包，S6 用作 flow 自测）

---

## 6. 依赖

S1、S2。后续 S6 引用 `uvm_lib.f` 与 `examples/minimal/`；S3b（RAL）、S3c（协议 VIP 导入）在本 story 之后。

## 7. 实施中修正的结论

- 之前记录的"config_db 通配/层级查找挂起"是误判：在 `/tmp` 下直接运行新编的 Verilator 二进制会卡在 macOS dyld（exit 137、无输出）；在项目 `build/` 下复核，`uvm_test_top.*` / `uvm_test_top.mid.*` 均命中。显式句柄的约定保留，理由改为 fail-loud。
- Verilator 的 `-f` 相对路径按 cwd 解析，不是按 filelist 所在目录；两份相对 filelist 不能同时用，S6 必须生成绝对路径的合并 filelist。
- monitor 采样：写入沿不能同时采读回值（旧值），须等下一拍。
