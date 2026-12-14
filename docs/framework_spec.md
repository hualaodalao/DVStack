# DvStack 验证框架规范

> 状态：S3c as-built（2026-12-11）；每实现完一个 story 更新
> 能力声明分三档：**已定义**（本文有 schema/约定）/ **已实现**（代码落地）/ **已验证**（有运行证据）。下文每项标注当前档位。

---

## 1. 复用什么 vs 自己写什么

| 关注点 | DvStack（framework，pip wheel） | user repo（`dv init` 生成） |
|---|---|---|
| RTL / design 仓库 | 不含；规定 design 仓库契约（§4.3）并提供契约骨架模板 | 不拷贝 RTL；`dv.toml` 登记设计仓库，`dv sync` 导入到 `.dv/designs/` |
| testbench 骨架 | `hdl/uvm_lib/`：base_test / base_env / base_sequence / scoreboard_base / coverage_base，hook-only 扩展 | `tb/<dut>/`：top、wrapper、env、DUT 专属 agent、config |
| 协议 VIP | `hdl/vip/<proto>/`：可选组件，用户按需加载；已提供 `vip.apb`（APB3 master）与 `vip.axi`（AXI4 master/slave）（§18） | 无（通用协议一律用 framework vip） |
| 宏行为模型 | `components.yaml` 登记，`dv sync` 拉取 | `.dv/components/`（gitignore） |
| 工具版本 | `toolchain.yaml` 规定，`dv` 校验 | 遵守，不覆盖 |
| 流程 | `src/dvstack/`：init / sync / lint / build / run / regress / coverage / gate | `Makefile` 薄封装转调 `dv` |
| testcase / testplan / c_cases | 提供 schema、ID 方案、检查 | `tests/` `testplan/` `c_cases/` `regress/testlists/` 全部用户编写 |
| 追溯链 | 提供 ID 规则与 lint | testplan ID → case → coverage 由用户仓库承载 |
| skills / docs | `skills/`（4 个 agent skill，英文，不随 wheel 打包）、`docs/`（中文手册） | 无 |

原则：framework 是流程与约束，不含任何 DUT 信息；user repo 不拷贝 framework 内容，通过 `dv.toml` 钉版本。

---

## 2. framework 仓库目录

所有随包内容在 `src/dvstack/` 内（HDL/模板/YAML 作为 package data 随 wheel 安装，用 `importlib.resources` 定位）；根目录只放 docs、skills、tests、.agent。

```
DvStack/
├── pyproject.toml              # name dvstack, script dv；package data: hdl/** templates/** *.yaml
├── Makefile                    # install / test / package
├── docs/framework_spec.md      # 本 spec
├── docs/methodology.md  testcase_guide.md  review_checklist.md  formal_guide.md  coverage_guide.md  gate_guide.md  c_case_guide.md  ral_guide.md  vip_guide.md  soc_guide.md
├── skills/                     # agent skills（S13，英文，不随 wheel）：README.md + dvstack-{flow,tb,testplan,debug}/{SKILL.md,references/}；debug 附只读 scripts/wave_probe.py
├── tests/                      # framework 自测（unittest）
├── examples/minimal/           # 骨架最小可运行示例（不随 wheel 打包；S6 flow 的首个验证对象）
├── examples/ref_subsystem/     # 参考 subsystem：APB3 配置 + AXI4 数据双通道、并发、C 辅助 case、formal、coverage、gate 全链路（S10）
├── examples/vip_minimal/       # 协议 VIP 接入示例：APB3 master + AXI4 master + AXI4 slave 三个 VIP 角色（S3c，§18）
├── examples/soc_minimal/       # SoC 级复用示例：软件驱动 + 被动观测 + 联合检查（S11，§19）
├── .agent/CONTEXT.md           # plan-s1/s2/s3、spike 报告
└── src/dvstack/
    ├── __init__.py  cli.py  init.py  testplan.py
    ├── flow/                    # S6：config / toolchain / sync / lint / filelist / build / run + backends/；S5：csrc
    ├── regress/                 # S7：testlist / runner / result / triage / report
    ├── formal/                  # S9：plan / elab / sby / runner / result
    ├── coverage/                # S8：dat / scope / plan / result / report / runner
    ├── gate/                    # S12：settings / checks / runner / result / report
    ├── toolchain.yaml          # §4.1
    ├── components.yaml        # §4.2
    ├── hdl/
    │   ├── uvm_lib/           # 强约束骨架（§6）：dvstack_pkg.sv、base/ agent/ scoreboard/ checker/ coverage/ vip/ clk_rst/ c/ ral/、uvm_lib.f、README.md
    │   ├── c/                 # C 平台 API（S5，§16）：dvstack_c_plat.h、dvstack_c_plat.c
    │   ├── vip/               # 协议 VIP（可选组件，S3c，§18）：apb/、axi/，各含 if + pkg + <proto>.f + README.md
    │   └── rtl_wrap/           # wrapper/bind 模板（S4）：wrap.sv.tmpl、bind.sv.tmpl、README.md
    └── templates/
        ├── project/            # user repo 脚手架（§3）：layout.yaml、dv.toml.tmpl、Makefile.tmpl、_meta/
        ├── tb/                 # tb 脚手架：<dut>_if / _pkg / _top / <dut>_tb.f（§3）
        ├── design/             # design 契约骨架（§4.3）：REPO.dv.f、deps.yaml、README.md
        ├── testplan/           # testplan 模板（§12）
        ├── testlist/           # smoke testlist 模板（§12.4）
        └── testcase/           # dir/rand/c/formal case 骨架（只实现 hook）
```

档位：目录与打包 **已实现**（S1）；`dv --version` / `dv init` **已验证**（干净 venv 装 wheel 后生成 demo）；`hdl/uvm_lib` 骨架 **已实现并在 Verilator 上验证**（S3，`examples/minimal` PASS/FAIL 路径）；`flow/`（sync/lint/build/run/wave）**已实现并在 Verilator 上验证**（S6；VCS backend 命令已实现但**未验证**）；`regress/`（testlist 展开 + 并行调度 + 结果库 + triage）**已实现并在 Verilator 上验证**（S7；VCS 未验证）；`rtl_wrap`（wrapper/bind 模板 + 示例 + 接入指南）**已实现并在 Verilator 上验证**（S4；VCS 未验证）；`coverage/`（dat 解析合并 + scope + testplan 对账 + 阈值 + 报告）**已实现并在 Verilator 上验证**（S8；VCS 未实现，按后端契约报"未实现"）；`gate/`（四项门禁 + waiver + 签核报告）**已实现并在 Verilator 上验证**（S12，纯读已有产物，不依赖仿真器）；C 辅助 case（`hdl/c/` 平台层 + `uvm_lib/c/` 桥 + `flow/csrc.py` + `dv lint` C1–C6）**已实现并在 Verilator 上验证**（S5；VCS 未验证；平台层用 pthread，Windows/MSVC 不支持）；寄存器模型接入（`uvm_lib/ral/` 两个基类 + `files.f` 的 `ral` 段 + backdoor 后端契约）**已实现并在 Verilator 上验证**（S3b，§17；VCS 未验证）；参考示例 `examples/ref_subsystem/` **已实现并在 Verilator 上验证**（S10：APB3 + AXI4 双通道、并发 outstanding / 多 ID / 乱序、C 辅助 case、3 条 formal、coverage、gate 全链路；S3b 补 RAL case 后 smoke 回归 12 job、gate PASS 零 waiver）；协议 VIP（`hdl/vip/{apb,axi}` + `components.yaml` 的 `kind: vip` 登记 + `dv lint` 放行已加载组件包 + 组件 filelist 检查）**已实现并在 Verilator 上验证**（S3c，§18；VCS 未验证），示例 `examples/vip_minimal/`（一个 DUT 上 APB3 master、AXI4 master、AXI4 slave 三个 VIP 角色）**已实现并在 Verilator 上验证**（4 个 case 全 PASS、smoke 回归 6 job 全 ok）；SoC 级复用（`uvm_lib/checker/dvstack_checker_base.sv` + `c_cases/_shared/` 约定 + lint C7）**已实现并在 Verilator 上验证**（S11，§19），示例 `examples/soc_minimal/`（软件驱动 + 被动观测 + 联合检查）**已实现并在 Verilator 上验证**（3 个正向 case 全 PASS、负向 case FAIL 退出码 1、smoke 回归 3 job 全 ok）；skills/ **已实现并在本机验证**（S13）：4 个英文 agent skill（`dvstack-flow` / `dvstack-tb` / `dvstack-testplan` / `dvstack-debug`），各含 `SKILL.md` + `references/`；`dvstack-debug` 附只读波形探针 `scripts/wave_probe.py`（VCD 走 stdlib 流式解析，FSDB 经 Verdi `fsdb2vcd` 按需转换，FST/GHW 需可选 pywellen、尚未实现）；不随 wheel 打包，安装靠 symlink/copy 到 agent 的 skills 目录；`tests/test_skills.py` 机械校验 frontmatter/引用/命令名/环境中立/全英文，`tests/test_wave_probe.py` 用真实 VCD 与 fake converter 验证探针。

---

## 3. user repo 目录（templates/project）

```
<user_repo>/
├── dv.toml                 # 项目配置（§5.1）
├── dv.lock                 # dv sync 产出，提交（§5.2）
├── Makefile                # 薄封装：make sync / build / run / regress
├── testplan/               # <dut>_testplan.yaml（真源，§12）；dv init 自带
├── tb/
│   └── <dut>/
│       ├── <dut>_tb.f      # tb 文件清单（dv init 生成；dv build 合并进总 filelist）
│       ├── top/            # <dut>_top.sv、<dut>_if.sv（dv init 生成）、clock/reset、bind
│       ├── wrappers/      # 平铺端口 wrapper（接 rtl/）
│       ├── configs/       # <cfg>.yaml（§7）
│       ├── agents/<if>/   # DUT 专属 agent
│       └── env/            # <dut>_pkg.sv（cfg/env/vseq，dv init 生成）+ agent/scoreboard/coverage/sequence
│   └── soc/               # SoC 级，同结构
├── tests/<dut>/            # directed/ random/ c/ formal/，文件名见 §8
├── ral/                    # 外部工具生成的 uvm_reg 模型（*.sv，按文件名排序编译，§17）；.rdl 等描述原件只作文档
├── c_cases/<dut>/
│   ├── README.md          # dv init 渲染：目录与入口符号契约（§16）
│   ├── common/            # 公共头、linker/startup
│   ├── golden/            # DPI-C golden（普通 C 函数，由 tb/<dut>/** import）
│   └── selftest/<case>/<case>.c   # 自检查 C 测试；入口 int <case>_main(void)
├── c_cases/_shared/       # 跨 dut 复用的驱动（只允许被 include / 链接，不得定义 `_main` 入口；§16.1）
├── formal/                # <dut>.yaml（top + 默认设置）+ README；运行产物 formal/results/（gitignore）
├── regress/testlists/     # <dut>_<tier>.yaml
├── build/                 # flow 产物，gitignore
├── regress/results/       # gitignore
├── coverage/              # <dut>.yaml（设置，提交）+ README；运行产物 coverage/results/（gitignore）
├── signoff/               # <dut>.yaml（门禁设置 + waiver，提交）+ README；运行产物 signoff/results/（gitignore）
└── .dv/                   # dv sync 导入产物，gitignore
    ├── components/<name>/ # 宏行为模型
    └── designs/<repo>/    # design 仓库 checkout（§4.3）
```

档位：**已实现**（`dv init` 由 `templates/project/layout.yaml` 生成，S1；tb 脚手架 if/pkg/top/filelist S3 补齐，产物在骨架上可编译可运行）；config 文件已生成示例，flow 行为 S6；`c_cases/<dut>/README.md` 与 c case 真骨架 S5 补齐。

---

## 4. 版本注册表

### 4.1 toolchain.yaml（framework 内，已定义）

范围四类：**仿真器**、**波形工具**、**Python**，外加可选的 **formal** 与 **coverage**。格式由 DvStack 规定，版本值由后续开发者按现场环境填写。

校验语义（S6 as-built）：`dv` 每条命令**只校验本次用到的工具**（build/run 查 `project.sim`，wave 查波形工具），不刷屏未用的商业工具；工具缺失即报错（`role: signoff` 的仿真器缺失时提示"签核仿真器"），`version` 为 `TBD` 时跳过比对，版本不符默认 warn、`--strict` 时报错。

```yaml
simulators:
  vcs:       {version: "TBD",  check: "vcs -ID", role: signoff}          # 开发者填写
  xrun:      {version: "TBD",  check: "xrun -version", optional: true}   # 开发者填写
  verilator: {version: "5.050", check: "verilator --version", role: local}  # 本机 bootstrap 仿真
waveform:
  verdi:     {version: "TBD",  check: "verdi -version", optional: true}    # 开发者填写
  surfer:    {version: "0.7.0", check: "surfer --version", optional: true}  # 本机波形查看
python:
  version: ">=3.11"
  check: "python3 --version"
formal:                                                                  # 可选组，只有 dv formal 校验
  sby:        {version: "0.71", check: "sby --version"}                 # 已验证（S9）
  yosys:      {version: "0.71", check: "yosys -V"}                       # 已验证（S9）
  z3:         {version: "5.4.1", check: "z3 --version"}                  # 已验证（S9）
  jaspergold: {version: "TBD", optional: true}                           # 商业 FPV，后续接入
  vcformal:   {version: "TBD", optional: true}
coverage:                                                               # 可选组，只产出工具原生产物时用
  verilator_coverage: {version: "5.050", check: "verilator_coverage --version", optional: true}  # 已验证（S8）
```

- `simulators` 的 `role`：`signoff`（签核用，缺失阻断）/ `local`（VCS 缺席时跑通流程）/ 缺省。`dv.toml` 的 `sim` 必须是其中一项。
- `formal` 整组可选：不用 formal 流程时不校验；`dv formal` 会校验本组全部三项（sby / yosys / z3），缺一即报错，商业工具（JasperGold/VC Formal）后续接入同一组。
- `coverage` 整组可选：dv 自己解析 dat，统计与判定不依赖本组；`verilator_coverage` 只用于 `coverage.info`（lcov）与 `annotate/`，缺失时 warn 并跳过这两项。商业工具（urg / IMC）后续接入同一组。
- Python 库版本由 pyproject 锁定，toolchain 只记解释器版本。不含综合工具。
- Verilator 跑 UVM 需 `verilator/uvm` fork（UVM 1800.2）；`sim = verilator` 时 **`dv sync`** 按 `simulators.verilator.uvm`（固定 commit 的 codeload tarball）拉取到 user repo `.tools/verilator-uvm/`（gitignore，不随 wheel 分发），解包后校验 `verify.file` 的 sha256，已存在且一致则跳过；编译固定 `+define+UVM_NO_DPI`。用户不可覆盖 toolchain。

### 4.2 components.yaml（framework 内，已实现：S3c）

```yaml
components:
  - name: lib.sram_model          # kind=lib：需 dv sync 拉取并校验 sha256
    kind: lib
    version: "TBD"
    source: "TBD"                 # 开发者指定服务器 artifact 地址，当前无
    sha256: "TBD"
    filelist: sram_model.f
  - name: vip.apb                 # kind=vip：随 wheel 安装，无需拉取、不记 sha256
    kind: vip
    version: "0.1.0"
    filelist: hdl/vip/apb/apb.f
  - name: vip.axi
    kind: vip
    version: "0.1.0"
    filelist: hdl/vip/axi/axi.f
```

`kind: vip` 的 `filelist` 是 **package 内路径**（相对 `src/dvstack/`），`dv sync` 只校验它存在并登记进 `dv.lock`；`kind: lib` 才拉取并校验 sha256。
DvStack 发布时随设计团队 lib release 更新 lib 条目并升 framework 版本；用户升级 framework 即得新 manifest。

### 4.3 design 仓库契约（已定义；只规定 filelist 与引用方式，不规定 design 内部目录/lint/cdc）

每个设计 git 仓库（含 common）只需满足两条：

**① 一个仓库一个 filelist，路径固定为 `filelists/<repo>.dv.f`**

例：`workerbee/filelists/workerbee.dv.f`、`common/filelists/common.dv.f`。

filelist 规则（`dv lint filelist` 检查，违反阻断 build）：
1. 文件路径相对仓库根，不含绝对路径、不含 `..`
2. 不出现指向其他仓库的 `-f`，不出现 `-pvalue`/`-parameters`（顶层参数归 dv config，§7）
3. `+define+`/`-define`/`+incdir+`/`-v`/`-y` 允许；与 dv config 的 define 同名不同值时 `dv build` 报错，同名同值放行

design 自己的综合/lint 用什么文件集不在本契约内。

组件 filelist（`kind: vip` / `kind: lib`）走同一套检查（`dv lint filelist` 违反即报错），路径基准是 **filelist 所在目录** 而不是仓库根（§18）。

**② 跨仓库依赖用仓库根 `deps.yaml` 声明**（无依赖则不需要该文件）

```yaml
deps:
  - name: common
    url: "git@…/common.git"
    ref: "v1.3.0"           # tag 或 commit
```

dv 侧引用：`dv.toml [design]` 登记顶层仓库（§5.1）；`dv sync` 递归解析 `deps.yaml` 克隆/切换到 `.dv/designs/<repo>/`，记录到 `dv.lock`；`dv build` 按依赖拓扑序（被依赖者在前）取各仓库 `filelists/<repo>.dv.f`，相对路径改写为绝对路径后生成 `build/<dut>/<cfg>/design.f`。design 内部如何组织目录、是否做 lint/cdc 不在本契约范围内。

**③ 平铺端口接入（wrapper / bind，已实现：S4）**

design 交付的是平铺端口的 Verilog，dv 侧在 `tb/<dut>/wrappers/<dut>_wrap.sv` 写 wrapper 把端口映射到 `<dut>_if`，`<dut>_top` 只例化 wrapper 并下发 vif；模板 `hdl/rtl_wrap/wrap.sv.tmpl`、断言模板 `hdl/rtl_wrap/bind.sv.tmpl`，完整步骤见 `docs/design_onboarding.md`。参数链固定为 `<dut>_top` 的 parameter → wrapper → DUT，由 tb config `params:` 覆盖顶层（§7）；wrapper 内不写死 DUT 参数。bind 文件放 `tb/<dut>/top/` 并写进 `<dut>_tb.f`，不改 design 源码。`tb/<dut>/<dut>_tb.f` 顺序：`<dut>_if.sv` → `<dut>_wrap.sv` → `<dut>_pkg.sv` → `<dut>_top.sv`（bind 追加在末尾）。`dv init` 不渲染 wrapper（脚手架没有真实 DUT 端口），只在 `tb/<dut>/wrappers/` 渲染 `README.md` 指向模板与接入指南。

---

## 5. 用户配置

### 5.1 dv.toml（已定义；`[[design]] path` 已实现：S6）

```toml
[framework]
version = "0.1.0"

[project]
name = "workerbee_dv"
duts  = ["workerbee"]
sim   = "vcs"

[components]
load = ["vip.axi", "lib.sram_model"]   # 未选的组件不拉取、不进 filelist

[[design]]                              # 顶层设计仓库，可多个；依赖仓库由 deps.yaml 递归带入
name = "workerbee"
url  = "git@…/workerbee.git"
ref  = "v0.4.1"                          # dv 取 filelists/<name>.dv.f
# 或本地目录（与 url/ref 二选一）：path = "design"
```

### 5.2 dv.lock 与 dv sync（已实现：S6）

`dv sync` 做三件事：
1. `sim = verilator` 时按 toolchain 拉取 verilator/uvm 到 `.tools/verilator-uvm/` 并校验 sha256
2. 按 `components.load` 对照 `components.yaml` 拉取 kind=lib 的组件到 `.dv/components/<name>/`，校验 sha256；kind=vip 只登记 package 内 filelist（`path` 相对 wheel 内的包目录，不拉取、不记 sha256，filelist 不存在即报错）
3. 按 `dv.toml [design]` 及其 `deps.yaml` 递归解析设计仓库：`url`/`ref` 形式 clone + `checkout --detach` 到 `.dv/designs/<repo>/`；`path` 形式不拷贝、不记 commit；同一仓库不同 url/ref 报错

解析结果写入 `dv.lock`：

```toml
[uvm]
url = "https://codeload.github.com/verilator/uvm/tar.gz/<commit>"
path = ".tools/verilator-uvm"

[[component]]
name = "vip.axi"
kind = "vip"
version = "0.1.0"
path = "hdl/vip/axi"
filelist = "axi.f"

[[design]]
name = "workerbee"
url  = "git@…/workerbee.git"
ref  = "v0.4.1"
commit = "…"
path = ".dv/designs/workerbee"
# 本地目录形式：local = true，path = "design"
```

不设全局缓存；删 `.dv/` 后重跑 `dv sync` 即可复现。

---

## 6. UVM 强约束骨架（hdl/uvm_lib，已实现：S3）

hook 签名、plusarg 约定与禁止项的完整版在 `src/dvstack/hdl/uvm_lib/README.md`；最小可运行样例在 `examples/minimal/`。

| 基类 | DvStack 固化职责 | 用户 hook |
|---|---|---|
| `dvstack_cfg_base` | 读 `+DV_TEST/+DV_CFG/+DV_SEED`；`is_active`/`drain_time_ns`/`wait_rst` | `apply_cfg()`（读 `+DV_PA_<KEY>`） |
| `dvstack_base_test` | build/run/report 流程、等复位、按 seed 重播种、`DV_RESULT` 行 + result yaml、FAIL 时 `$fatal(1)` | `create_cfg()` `set_config()` `build_env()` `run_test_sequence(phase)` |
| `dvstack_base_env` / `dvstack_virtual_sequencer` | 建 `vseqr`、持有 `cfg` | `create_components()` `connect_extra()` |
| `dvstack_base_sequence` | `pre_start()` 取 `env`/`cfg` | `body()` |
| `dvstack_agent_base #(REQ,RSP)` | active/passive、连 sequencer↔driver | `create_monitor()` `create_sequencer()` `create_driver()` |
| `dvstack_driver_base` / `dvstack_monitor_base` | get/item_done 循环；analysis port | `drive_item()` `build_extra()` / `observe()` `build_extra()` |
| `dvstack_scoreboard_base #(T)` | `exp_imp`/`act_imp`、期望队列、in-order 比对、mismatch 计入 `dvstack_metrics` | `compare()` `item_str()` |
| `dvstack_checker_base #(T)`（S11） | act-only（无期望队列）：`act_imp` → `check()`，失败计入 `dvstack_metrics`，`report_phase` 打 `checker: checked=<n> failed=<m>` | `check(t)` `item_str(t)` |
| `dvstack_coverage_base #(T)` | `uvm_subscriber` 接口 | `sample()` |
| `dvstack_vip_adapter #(VIP_TXN, DV_TXN)` | 三方 tx 转出 `ap` | `convert()` |
| `dvstack_c_bridge_base`（S5） | C 线程生命周期、每拍轮询平台请求、objection、把 C 状态写进 `dvstack_metrics::c_status` | `wait_ready()` `wait_tick()` `c_write32(addr,data)` `c_read32(addr,output data)` |
| `dvstack_ral_base`（S3b） | 建模型 / adapter / `lock_model` / `set_sequencer` / auto-predict / backdoor 分支；`set_map_endianness()` 工具 | `create_model()` `create_adapter()` `get_sequencer()` `get_hdl_path_root()` `apply_mapping()` |
| `dvstack_reg_adapter_base #(BUS_TXN)`（S3b） | `provides_responses=0`、`reg2bus`/`bus2reg` 骨架与类型检查 | `create_txn(rw)` `fill_op(txn,rw)` |

三层约束：① 流程方法在基类封住（骨架类不用 `final`；模块级 `final` 块可用，`dv build` 生成的 `dvstack_exit.sv` 用它；基类 fail-loud：`build_env()` 未给 `env` 赋值则 build_phase 立即 `UVM_FATAL`），用户只实现 hook；② `dv lint`（已实现）做 6 条正则级结构检查——test 文件恰好一个类且类名 = 文件名、直接或经另一个 test 继承 `dvstack_base_test`；不覆盖 phase 方法；`run_test()` 只在 `tb/<dut>/top/<dut>_top.sv`、`$finish`/`$fatal` 禁用；不写 `$value$plusargs`/`$test$plusargs`；config_db scope 不含通配；import 的 `<name>_pkg` 既不是 `duts`、也不是框架包（`uvm`/`dvstack`）、也不在 `ral/*.sv` 或 `dv.lock` 已加载组件目录的 `*_pkg.sv` 里才记 WARN——ERROR 时 `dv build` 拒绝编译；③ 结果行格式固定：

```
DV_RESULT: TEST=<test_id> CONFIG=<cfg> SEED=<seed> STATUS=<PASS|FAIL>
```

`STATUS=FAIL` 条件：`UVM_ERROR + UVM_FATAL > 0` 或 `dvstack_metrics::mismatches > 0`，或（S5）`dvstack_metrics::c_status` 为 FAIL、或 case 名 kind 为 `c` 而未回报 PASS。`+DV_RESULT_FILE` 指定路径时同时写 yaml（test/config/seed/status/compared/mismatches/uvm_errors/c_status），regress 只解析该行判定 pass/fail。判定结果同时写入 `dvstack_metrics::exit_status`（0/1，未跑到 report_phase 为 -1），供 `dv build` 生成的 `dvstack_exit.sv` 在进程退出前使用。

传递约定：cfg / vif 用显式句柄（`env.cfg = cfg`、`agt.vif = vif`、`denv.vif = vif`），漏传立即 fatal；config_db 只用于 top → test 的 vif 分发（scope 固定 `"uvm_test_top"`，key 精确名 `clk_rst_vif` / `vif`）。`dvstack_metrics` 为静态类（一次仿真一个总结果）。

仿真器约束（Verilator 冒烟路径，spike 结论见 `.agent/spike-verilator-uvm.md`）：固定 `+define+UVM_NO_DPI`，不用 `uvm_hdl_*` backdoor；virtual interface 不与 `null` 比较；`` `uvm_analysis_imp_decl `` 放 package scope；功能覆盖率只在 VCS 采集。三方 VIP 接入方式见 README；寄存器模型导入已实现（S3b，§17），协议 VIP 导入由 S3c 实现。

---

## 7. tb config 机制（已实现：S6）

`tb/<dut>/configs/<cfg>.yaml`：

```yaml
name: cfg_wide
defines:  { WIDTH: 32, MODE: 1 }     # 编译期 → files.f 末尾 +define+WIDTH=32
params:   { DATA_W: 64 }             # 编译期 → verilator -GDATA_W=64 / vcs -pvalue+DATA_W=64
plusargs: { FEATURE: "fp8" }         # 运行期 → +DV_PA_FEATURE=fp8
clk_ns:   10                         # 可选 → +DV_CLK_NS
rst_ns:   100                        # 可选 → +DV_RST_NS
```

- flow 为每个 config 生成独立 build 目录 `build/<dut>/<cfg>/`，避免反复重编；`dv run` 自动传 `+DV_CFG=<cfg>`，用户代码不出现宏或 plusarg 字面量。
- `--config` 缺省规则：`tb/<dut>/configs/` 只有一个 yaml 用它，没有 yaml 用 `default`（空 defines/params/plusargs），多个必须指定。
- 不同 config 不同 case：testlist 条目带 `configs:` 过滤（缺省=全部）：

```yaml
- test: workerbee_tp01_rand_01
  configs: [cfg_wide, cfg_narrow]
  seeds: 5
  tier: nightly
```

- `dv run -t <test>` 自动选 config；`dv regress` 按 config 展开 test × config × seed（**已实现：S7**，`configs: all` 展开为 `tb/<dut>/configs/` 全部 yaml，无 config 目录时为 `default`，与 `--config` 缺省规则一致）。

---

## 8. 追溯 ID 与命名（已定义）

| 对象 | 规则 | 示例 |
|---|---|---|
| testplan | `TP-<dut>-<nn>` | `TP-workerbee-01` |
| testpoint | `TP-<dut>-<nn>.<mm>` | `TP-workerbee-01.02` |
| testcase 文件 | `<dut>_tp<nn>_<mm>_<kind>_<idx>`，kind ∈ dir/rand/c/formal | `workerbee_tp01_02_rand_01.sv` |
| testlist | `<dut>_<tier>.yaml`，tier ∈ smoke/nightly/weekend | `workerbee_nightly.yaml` |
| config | `cfg_<feature>` | `cfg_wide` |
| regression run | `regress/results/<dut>_<tier>_<YYYYMMDD>_<hash>/`（同日同 hash 重复跑追加 `_r2`、`_r3`…） | `workerbee_nightly_20261202_a1b2c3/` |
| regression job | `regress/results/<run>/runs/<dut>/<cfg>/<test>_s<seed>[_i<k>]/` | `…/runs/workerbee/cfg_wide/workerbee_tp01_01_rand_01_s2/` |
| 单次 `dv run` | `regress/results/runs/<dut>/<cfg>/<test>_s<seed>/` | `regress/results/runs/demo/cfg_example/demo_tp01_01_dir_01_s1/` |

---

## 9. 命令面（dv CLI）

| 命令 | 职责 | 档位 |
|---|---|---|
| `dv --version` | 输出 framework 版本 | 已验证（S1） |
| `dv init [path] --dut <name>` | 由 templates/project 生成 user repo，已存在 dv.toml 则拒绝 | 已验证（S1） |
| `dv sync` | 拉取 UVM 源码与 components，导入 design 仓库，写 dv.lock | 已验证（S6，Verilator + 本地/git design） |
| `dv lint` | 结构检查 6 条（基类继承、phase 覆盖、plusarg 字面量、config_db 通配等）+ C 辅助 case 规则 C1–C6（§16）；`import <name>_pkg` 放行 `ral/*.sv` 的包名（§17）与 `dv.lock` 里已加载组件目录下的 `*_pkg.sv` 词干（§18） | 已验证（S6；C 规则 S5；RAL 放行 S3b；组件放行 S3c） |
| `dv testplan check [file]` | 校验 testplan（§12.3 规则）、孤儿 case、testlist 引用；默认 `testplan/*_testplan.yaml` | 已验证（S2） |
| `dv testplan md [--out F] [file]` | 渲染 Markdown 视图（派生，不提交） | 已验证（S2） |
| `dv lint filelist` | 检查 design 仓库 `filelists/<repo>.dv.f` 契约（§4.3 三条规则）与 `dv.lock` 里组件的 filelist（同一套规则，基准是 filelist 所在目录，§18） | 已验证（S6；组件 S3c） |
| `dv build [--dut --config] [--cov]` | lint → 生成 `build/<dut>/<cfg>/files.f` → 编译（增量）；`--cov` 编 coverage 变体 `build/<dut>/<cfg>/cov/`；`dv.lock` 里的组件在 uvm_lib 之后、design 之前生成 `# component <filelist 名>` 段（§18）；存在 `c_cases/<dut>/` 时生成 C 控制源并把 C 源挂到编译命令行（§16）；存在 `ral/` 时在 design 之后插入 `# ral` 段，后端不支持 HDL backdoor 时追加 `+define+DVSTACK_NO_HDL_BACKDOOR`（§17） | 已验证（S6，Verilator；VCS 未验证；`--cov` S8；C 挂接 S5；RAL S3b；组件 S3c） |
| `dv run -t <test> [--config --seed --wave --timeout --build-only --cov]` | 未编译先 build，跑单 test，解析 `DV_RESULT` 决定退出码；`--cov` 在 run 目录写 `coverage.dat` | 已验证（S6，Verilator；`--cov` S8） |
| `dv wave [--dut --config -t --seed]` | 打开最近一次 run 的波形（verilator→surfer；vcs→verdi） | 已实现（S6；viewer 未在 CI 验证） |
| `dv wave --run-dir <dir>` | 打开指定 run 目录的波形（回归报告里的复现命令） | 已验证（S7，Verilator + surfer） |
| `dv wave --file <vcd>` | 打开任意波形文件（formal 反例 / cover trace） | 已验证（S9，surfer） |
| `dv regress [-l <testlist>] [--tag --exclude-tag --jobs --retries --retry-all --seed-base --timeout --wave --wave-on-fail --only-failed --list --junit --all --cov]` | 并行回归 + triage：testlist 展开、串行预 build、线程池调度、重试、失败聚类、summary/report/junit；`--cov` 让每个 job 写 `coverage.dat` | 已验证（S7，Verilator；VCS 未验证；`--cov` S8） |
| `dv formal [-t <case>]... [--dut --config --mode bmc\|prove\|cover --depth --timeout --engine smtbmc\|pdr --multiclock --jobs --list]` | 用 sby 跑 testplan 里的 formal case：生成 `.sby`/harness、预检端口映射、判定 status/expect、出 summary/report | 已验证（S9，sby 0.71 + yosys 0.71 + z3 5.4.1） |
| `dv coverage [--dut --config --run-id --dat --all-configs --annotate --list]` | 合并 run 的 dat → scope 过滤 → code 统计 → testplan 对账 → 阈值判定 → 工具原生产物 + dv 报告 | 已验证（S8，Verilator；VCS 未实现） |
| `dv gate [--dut --tier --regress --formal --coverage --list]` | 签核门禁：只读 regress / coverage / formal 已有产物 + testplan + `signoff/<dut>.yaml`，四项判定 + waiver 匹配，出 summary/report | 已验证（S12，纯读产物，不重跑） |

flow 产物（S6 as-built）：`build/<dut>/<cfg>/{files.f,build.log,obj_dir/,.build_stamp,dvstack_wave.sv,dvstack_exit.sv}`；`regress/results/runs/<dut>/<cfg>/<test>_s<seed>/{sim.log,result.yaml,trace.vcd|trace.fsdb}`。`dv build` 增量判定用 `.build_stamp`（files.f 内容 + 各源文件 mtime/size 的 sha256；源文件含 filelist 列出的文件与 `+incdir+`/`-y` 目录下的 HDL 文件），不变即跳过编译。波形由 `dv build` 生成的 `dvstack_wave.sv`（bind 到 `<dut>_top`，`+DV_WAVE=<path>` 才落盘）产生；本机 Verilator 缺 lz4 头，`--trace-fst` 不可用，故 Verilator 落 VCD。Verilator 后端另生成 `dvstack_exit.sv`（bind 到 `<dut>_top` 的 `final` 块）：`report_phase` 把判定写进 `dvstack_metrics::exit_status`，`final` 块在最后一拍波形落盘后 flush 并 DPI `_exit(status)`，绕开上游 5.050 在进程析构阶段因 `VlProcess::t_currentp` 悬垂导致的 heap 破坏 abort；`exit_status` 为 -1 时不介入，FAIL 仍走 `$fatal(1)`。Verilator 编译命令固定带 `--assert`（S4）：bind 的立即断言生效，断言失败即终止仿真（`%Error … Assertion failed` → `Verilog $stop`）、没有 `DV_RESULT` 行，`dv run` 判 FAIL、回归里 kind 为 `crash`；VCS 侧断言开关未验证。存在 `c_cases/<dut>/` 时另生成 `dvstack_c_ctrl_pkg.sv` / `dvstack_c_ctrl_bind.sv` / `dvstack_c_dispatch.c`，C 源走编译命令行不进 `files.f`（S5，§16）。

回归产物（S7 as-built）：`regress/results/<run_id>/{summary.json,report.md}` + `runs/<dut>/<cfg>/<test>_s<seed>[_i<k>]/`；每次回归另往 `regress/results/history.jsonl` 追加一行（run_id、起止、jobs/ok/bad、bad_tests）。判定：kind ∈ `pass`（`DV_RESULT STATUS=PASS` 且 rc=0）/ `fail`（有 `DV_RESULT` 行但 FAIL 或 rc≠0）/ `crash`（无 `DV_RESULT` 行）/ `timeout`；`verdict = ok` 当且仅当 `kind == expect`（`expect: fail` 让负向 case 能进回归）。失败聚类签名 = `kind|首个 UVM_ERROR/UVM_FATAL 的 id|归一化消息`（数字/十六进制/路径替换为占位符）。重试默认 0，且只重试 `crash`/`timeout`（`--retry-all` 放开），每次尝试都记进 `attempts`。`--wave-on-fail` 对不符合期望的 job 用同 seed 复跑一次带波形（落 `runs/…/<job>/wave/`），两次 kind 不一致标 `nondeterministic`；`iterations > 1` 时同一 (test, config, seed) 各次结果不一致同样标 `nondeterministic`。退出码：全部 job `verdict=ok` 为 0，否则 1（build 失败、testlist 非法、lint ERROR 也为 1）。

覆盖率产物（S8 as-built）：采集侧 per-run `coverage.dat` 由仿真写出、dv 只读不改写；`dv coverage` 产出 `coverage/results/<dut>_cov_<YYYYMMDD>_<hash6>/{merged.dat,scoped.dat,coverage.info,annotate/,summary.json,report.md}` 并往 `coverage/results/history.jsonl` 追加一行（run_id、dut、configs、scope、数据源数、verdict、gaps、code 各类型 pct、functional_pct）。`merged.dat` 是全量合并（含 UVM/tb/design 全部点，工具原生，可再合并），`scoped.dat` 是 scope/exclude 过滤后的签核子集（dv 的 code 统计与 `annotate/` 都以它为准）。不带 `--cov` 时编译与运行路径与 S6/S7 一致（普通构建不带 `--coverage`，helper `.cpp` 不参与编译）；coverage 构建落在独立变体目录 `build/<dut>/<cfg>/cov/`。

签核产物（S12 as-built）：`dv gate` 产出 `signoff/results/<dut>_gate_<YYYYMMDD>_<hash6>/{summary.json,report.md}` 并往 `signoff/results/history.jsonl` 追加一行（run_id、dut、tier、四项门禁状态、verdict、已用 waiver 数、warnings 数）；hash 取三个数据源 run_id + tier + testplan sha256 + `signoff/<dut>.yaml` sha256 + dvstack 版本。门禁只读不改写：regress / formal / coverage 的 `summary.json` 与 testplan 在判定前后 sha256 不变。

仿真器种子（S10 as-built）：`Backend` 新增 `seed_args(seed)`（基类 `NotImplementedError`；Verilator `+verilator+seed+{seed or 1}`，VCS `+ntb_random_seed={seed or 1}`），`dv run` / `dv regress` 在拼好 plusargs 后追加它。此前框架只把 seed 交给 `dvstack_base_test` 重播种，用户代码里的 `$urandom` 不随 `--seed` 变化（Verilator 默认 `m_randSeed = 1`），不同 seed 的覆盖率 DB 完全相同；`+verilator+seed+0` 会让 Verilator 随机取种子而不可复现，所以 0 兜成 1。

---

## 10. 新人路径（首次完成一次验证）

1. `python3 -m venv .venv && .venv/bin/pip install git+ssh://…/DvStack.git@vX.Y` → `dv --version`（**已验证**：wheel 安装 + `--version`）
2. `dv init my_dv && cd my_dv` → 编辑 `dv.toml`：duts、components、`[[design]]`（**已验证**：目录与渲染）
3. `dv sync` → 检查 `dv.lock` 中 UVM / 组件 / design 仓库版本（**已验证**：S6）
4. 在 `dv.toml [[design]]` 登记设计仓库（`url`+`ref` 或本地 `path`），`dv lint filelist` 确认 filelist 契约；在 `tb/<dut>/wrappers/` 按 rtl_wrap 模板写平铺 wrapper（**已验证**：S4，`examples/minimal` + `docs/design_onboarding.md`）
5. `tb/<dut>/configs/` 写 config，`tb/<dut>/env/` 按 §6 hook 实现 env（S3）
6. `tests/<dut>/` 按 §8 命名写 case，在 `testplan/<dut>_testplan.yaml` 登记，`dv testplan check && dv testplan md`（**已验证**：S2）
7. `dv lint && dv build --dut <dut>` → `dv run -t <test>` → 日志末尾查 `DV_RESULT` 行（**已验证**：S6，Verilator）
8. `dv regress -l <testlist>` → `regress/results/<run_id>/report.md` 看 triage 报告；失败用 `--only-failed <run_id>` 复跑、`dv wave --run-dir …` 看波形（**已验证**：S7，Verilator）

---

## 11. 变更记录

| 日期 | story | 变更 |
|---|---|---|
| 2026-12-02 | S1 | 定稿两层模型、design 契约（`filelists/<repo>.dv.f` + `deps.yaml`）、toolchain 四组（仿真器/波形/Python/可选 formal）；framework 骨架与 `dv init` 落地并验证 |
| 2026-12-02 | S2 | 新增 §12 testplan/testlist schema 与追溯规则；`dv testplan check/md`；方法学、testcase 规范、review checklist 三份文档 |
| 2026-12-02 | S3 | §6 更新为 as-built（hook 签名、`+DV_PA_<KEY>`、`DV_RESULT` 判定与 yaml、显式句柄传递、Verilator 约束）；§2/§3 补 `examples/minimal/`、`templates/tb/`、`<dut>_tb.f`；§8 修正 case 文件名示例；RAL / 协议 VIP 导入拆为 S3b / S3c |
| 2026-12-09 | S6 | §2/§4.1/§5.1/§5.2/§6/§7/§9 更新为 as-built：`flow/` 模块、`dv sync`（UVM 拉取 + 组件 + design url/path + deps 递归）、`dv lint` 6 条规则与 `dv lint filelist`、`dv build`（合并绝对路径 filelist + define 冲突 + 增量）、`dv run`（plusargs 拼装 + 超时 + `DV_RESULT` 判定）、`dv wave`；driver/monitor 新增 `build_extra()` hook；tb config 补 `clk_ns`/`rst_ns`；VCS backend 标未验证；增量判定覆盖 `+incdir+`/`-y` 目录下的 HDL 文件；新增 Verilator `dvstack_exit.sv` 退出 hook（绕开上游 5.050 析构阶段 heap 破坏 abort） |
| 2026-12-09 | S7 | §7/§8/§9/§12.4 更新为 as-built：新增 `src/dvstack/regress/`（testlist / runner / result / triage / report）与 `dv regress`（testlist 展开 test × config × seed × iteration、tag 过滤、串行预 build + 线程池并行、crash/timeout 重试、`expect: fail`、`--wave-on-fail` 与 nondeterministic 标记、失败聚类、`summary.json` + `report.md` + `history.jsonl` + `--junit`、`--only-failed`）；`flow/run.py` 拆出 `simulate()`（`dv run` 行为不变）；`dv wave` 新增 `--run-dir`；testlist schema 补 `seed_base`/`iterations`/`tags`/`retries`/`timeout`/`expect` 并对未知字段报错 |
| 2026-12-09 | S4 | §2/§4.3/§9/§10 更新为 as-built：新增 `hdl/rtl_wrap/{wrap.sv.tmpl,bind.sv.tmpl}` 与 README（if 模板仍以 `templates/tb/if.sv.tmpl` 为唯一真源）；Verilator 编译命令加 `--assert`；`examples/minimal` 改为 wrapper 接入（`tb/demo/wrappers/demo_wrap.sv`、`demo_top` 参数链、`tb/demo/top/demo_sva_bind.sv`、`cfg_narrow.yaml` 核对 `-G` 参数链），三条用例与 smoke 回归行为不变；`dv init` 渲染 `tb/<dut>/wrappers/README.md`，`<dut>_tb.f` 模板修正合并顺序注释并加注释掉的 wrapper 行；新增 `docs/design_onboarding.md`；review checklist 补 wrapper/参数链/bind 检查项 |
| 2026-12-09 | S9 | §3/§4.1/§9 更新并新增 §13：新增 `src/dvstack/formal/`（plan / elab / sby / runner / result）与 `dv formal`（testplan 展开、设置合并、工具校验、yosys 预检与端口映射、harness + `.sby` 生成、sby 运行与状态解析、summary/report/history）；白盒观测用 `expose` + 生成的 harness（不用 `bind`、不用层次引用）；`dv wave` 新增 `--file`，`open_wave` 改用绝对路径；`dv lint` 把 `tests/<dut>/formal/` 纳入通用禁令但不做 UVM 结构检查；toolchain `formal` 组补 yosys/z3 并改为 `dv formal` 必校；`dv init` 渲染 `formal/README.md`；`examples/minimal` 加两条 formal case（正向 + `expect: cex`），新增自包含例子 `examples/formal_minimal/`；新增 `docs/formal_guide.md` |
| 2026-12-10 | S8 | §2/§3/§4.1/§9 更新并新增 §14：新增 `src/dvstack/coverage/`（dat / scope / plan / result / report / runner）与 `dv coverage`（dat 解析归一化与合并、scope/exclude 过滤、code 分类统计、testplan 双向对账、阈值判定、工具原生产物 + dv 报告）；`Backend` 增加覆盖率契约（Verilator 实现，VCS 报"未实现"）；`dv build/run/regress` 新增 `--cov` 与独立构建变体 `build/<dut>/<cfg>/cov/`（`dvstack_cov.cpp` + cov 版 `dvstack_exit.sv`，三条退出路径都落盘）；toolchain 新增可选 `coverage` 组；`dv init` 渲染 `coverage/README.md`，`.gitignore` 由 `coverage/` 改为 `coverage/results/`；`examples/minimal` 的 `demo_coverage` 改为 `with function sample()` 形态并新增 `coverage/demo.yaml`；新增 `docs/coverage_guide.md` |
| 2026-12-10 | S12 | §2/§3/§9 更新并新增 §15：新增 `src/dvstack/gate/`（settings / checks / runner / result / report）与 `dv gate`（四项门禁判定、数据源缺失与 testlist 陈旧硬校验、waiver 匹配/过期/僵尸、summary/report/history）；formal summary 加性新增 `expect_explicit`；`dv init` 渲染 `signoff/README.md`，`gitignore.tmpl` 补 `formal/results/` 与 `signoff/results/`；`examples/minimal` 新增 `signoff/demo.yaml`（含三条示例 waiver）；新增 `docs/gate_guide.md` |
| 2026-12-10 | S5 | §2/§3/§6/§9 更新并新增 §16：新增 `src/dvstack/hdl/c/{dvstack_c_plat.h,dvstack_c_plat.c}`（pthread 平台层 + `DVSTACK_C_API`）、`uvm_lib/c/{dvstack_c_ctrl_base.sv,dvstack_c_bridge_base.sv}`、`flow/csrc.py`、`lint_c_cases()`（C1–C6 + 反向规则）与 backend C 契约（`c_supported`/`require_c`/`c_build_args`）；`dvstack_metrics` 加 `c_status`，`dvstack_base_test` 把 C 状态折进 PASS/FAIL 且 `result.yaml` 加 `c_status:`；`flow/run.py` 加独立的 c case 状态检查；`dv build` 生成 ctrl pkg/bind + dispatch、C 源走命令行并进 stamp；`dv init` 渲染 `c_cases/<dut>/README.md`，`c_test.sv.tmpl` 改真骨架；`examples/minimal` 加 golden + 自检查 C case（新 testpoint `TP-demo-01.05`）并重跑 regress/coverage/gate；新增 `docs/c_case_guide.md` |
| 2026-12-10 | S10 | §2/§9 更新并新增参考示例 `examples/ref_subsystem/`（APB3 配置通道 + AXI4 数据通道；11 个 case：dir / rand / c / formal，含一条负向；并发 case 覆盖 outstanding、多 ID、跨 ID 乱序；C golden 覆盖配置寄存器语义）与 `docs/reuse_guide.md`（换 DUT 的改动文件清单、双通道搭法、并发总线的 driver/monitor/scoreboard 做法、VIP 替换点）；框架侧唯一改动是新增后端契约 `Backend.seed_args()`（Verilator `+verilator+seed+`、VCS `+ntb_random_seed=`，`flow/run.py` 的 `simulate()` 追加）并补两条单测；as-built：smoke 回归 11 job 全 ok、coverage gaps 0 / unregistered 0、formal 3 case 全 ok（含 `expect: cex`）、`dv gate` PASS 零 waiver |
| 2026-12-11 | S3b | §2/§3/§6/§9 更新并新增 §17：dv 只读入外部工具生成的 uvm_reg 模型（不编译 SystemRDL、不进 toolchain）；`flow/filelist.py` 在 design 之后插入 `ral/*.sv` 段；`uvm_lib/ral/{dvstack_ral_base.sv,dvstack_reg_adapter_base.sv}`（装配流程 + `provides_responses=0` 适配器骨架 + `set_map_endianness()`）；后端契约 `hdl_backdoor_supported`（Verilator false → `+define+DVSTACK_NO_HDL_BACKDOOR`，backdoor 组件 connect_phase fatal）；`dv lint` 放行 `ral/*.sv` 的包名；`examples/ref_subsystem` 补 `ral/`、APB driver 响应写回、`refsub_ral` 与 `TP-refsub-05.01`（P0）；新增 `docs/ral_guide.md`；as-built：smoke 回归 12 job 全 ok、coverage PASS、formal 3/3 ok、`dv gate` PASS 零 waiver、单测 258 个全绿、backdoor 守卫负向验证为 fatal |
| 2026-12-11 | S3c | §1/§2/§4.2/§4.3/§5.2/§6/§9/§17.4 更新并新增 §18：框架自带 `hdl/vip/apb`（APB3 master）与 `hdl/vip/axi`（AXI4 master 发激励 + slave 内存模型），只依赖 `uvm_pkg`；`components.yaml` 登记 `vip.apb`/`vip.axi`（`kind: vip`，filelist 为 package 内路径），`dv sync` 只登记不拉取、不记 sha256，`dv build` 在 uvm_lib 之后、design 之前生成 `# component <filelist 名>` 段；`dv lint` 放行 `dv.lock` 已加载组件目录下的 `*_pkg.sv`，`dv lint filelist` 增加组件 filelist 检查；新增自包含示例 `examples/vip_minimal`（4 个 case、smoke 回归 6 job）与 `docs/vip_guide.md`；as-built：示例 `dv lint` / `dv lint filelist` / `dv testplan check` 全 OK、4 个 case 全 PASS、`dv regress` 6/6 ok、单测 270 个全绿、ref_subsystem 未受影响 |
| 2026-12-11 | S11 | §2/§3/§6/§16 更新并新增 §19：新增 `uvm_lib/checker/dvstack_checker_base.sv`（act-only 检查基类，进 `uvm_lib.f` 与 `dvstack_pkg.sv`）；新增 `c_cases/_shared/` 约定（`flow/csrc.py` 追加源/头/incdir，仅当 `c_cases/<dut>` 存在；`lint_c_cases` 新增 C7 禁止 `_shared` 定义 `_main` 入口）；新增自包含示例 `examples/soc_minimal`（dut `socdemo`：APB3 从口 + 双端口 SRAM + 描述符链 DMA + 中断，4 个 c case 含一条负向）与 `docs/soc_guide.md`；as-built：示例 `dv lint` / `dv lint filelist` / `dv testplan check` 全 OK、3 个正向 case 全 PASS（compared 117 / 73 / 175、mismatches 0、`c_status=1`）、负向 case FAIL 退出码 1（8 条写冲突）、`dv regress` 3/3 ok、单测 278 个全绿、ref_subsystem（12/12、coverage PASS、formal 3/3、gate PASS 零 waiver）与 vip_minimal（6/6）、minimal（5/5）未受影响 |
| 2026-12-14 | S13 | §1/§2 更新：新增根目录 `skills/`（不随 wheel），4 个英文 agent skill —— `dvstack-flow`（命令面/产物/退出码/工具与编译期排错）、`dvstack-tb`（hook-only 铁律、hook 签名、Verilator 限制、VIP/RAL/C 桥/SoC 接入）、`dvstack-testplan`（ID 契约、testlist schema、登记流程、七类评审）、`dvstack-debug`（log→波形→RTL 定位流程，只定位不改代码）；`dvstack-debug/scripts/wave_probe.py` 只读探针：VCD stdlib 流式解析（`--list/--timescale/--at/--window/--edges` + `--scope/--signals/--filter`、事件上限），FSDB 经 `fsdb2vcd` 下推 `-s/-level/-bt/-et` 按需转换（`--cache` 复用、`--keep-converted` 保留、中间文件只写临时目录），FST/GHW 明确报缺 pywellen；新增 `tests/test_skills.py`（frontmatter/引用/仓库路径/`dv` 子命令/无机器路径/无密钥/正文全英文）与 `tests/test_wave_probe.py`（fixture + 仓库内真实 formal trace + fake converter）；as-built：两个测试文件 25 项全绿、全量单测 303 项全绿；`examples/soc_minimal` 走查 `dv lint` / `lint filelist` / `testplan check` 全 OK、`dv regress` 3/3 ok，负向 case FAIL 退出码 1（8 条写冲突），探针在 t=1085 取到 `addr=0x040 wdata=0xe0000000`（checker 在 t=1095 报错）；实测记录三条坑：`dv run --wave` **间歇性**启动即 SIGABRT（带波形 6/20 崩、不带 0/6；抬栈软上限到 64 MB 无效，崩溃报告统一签名 `malloc_zone_error` / `free_list_checksum_botch` 落在 `uvm_coreservice_t::get`，属上游 Verilator 5.050 堆破坏，那条栈告警是幌子）、Verilator VCD 头写 `1ps` 但时间戳数值与 UVM 日志 ns 时刻同尺度、向量信号名带位宽后缀；framework 代码零改动 |

---

## 12. testplan 与追溯（已实现：S2）

### 12.1 真源与派生

`testplan/<dut>_testplan.yaml` 是唯一真源（人工编辑、提交、review）；`dv testplan md` 渲染的 Markdown 只给人看，不提交。`dv init` 自带模板与一个示例 random case，使新仓库 `dv testplan check` 直接通过。

### 12.2 testplan schema

```yaml
dut: workerbee
version: 0.1
features:
  - id: F1
    name: AXI 写通道
    desc: …
    testpoints:
      - id: TP-workerbee-01.01          # TP-<dut>-<nn>.<mm>
        desc: 突发写 256B 对齐
        priority: P0                     # P0 签核必需 | P1 重要 | P2 补充
        method: [rand]                   # dir | rand | c | formal，主方法一个
        cases: [workerbee_tp01_01_rand_01]
        coverage: [cg_workerbee_tp01_01.burst_len]   # 可选
        configs: all                     # all 或 [cfg_wide, cfg_narrow]
        status: draft                    # draft | reviewed | passing | covered | signed
```

标识符对应：testpoint ID `TP-workerbee-01.01` ↔ case `workerbee_tp01_01_<kind>_<idx>` ↔ covergroup `cg_workerbee_tp01_01`。

### 12.3 规则（`dv testplan check`，ERROR 阻断，WARN 提示）

1. `dut` 在 `dv.toml` `project.duts` 中；feature id、testpoint id 唯一且符合格式，dut 部分一致
2. priority / method / status 取值合法；method 非空
3. case 名符合格式、属于本 testpoint、kind ∈ method、文件存在于 `tests/<dut>/<kind-dir>/<case>.sv`；无 case 且 method 不含 formal → WARN
4. `coverage` 项为 `cg_<dut>_tp<nn>_<mm>[.<coverpoint>]` 且属于本 testpoint
5. `configs` 引用的 config 存在于 `tb/<dut>/configs/`（以文件名 stem 为 id）
6. `tests/<dut>/**/*.sv` 每个文件名符合 case 格式且已登记（否则 unrecognized / orphan）
7. `regress/testlists/<dut>_*.yaml` 中 `test` 已登记、`tp` 存在

### 12.4 testlist schema（已实现：S7）

```yaml
dut: workerbee
tier: smoke                              # smoke | nightly | weekend
defaults: {configs: all, seeds: 1}       # 可选；seeds 为 int N（seed_base..seed_base+N-1）或显式 list
tests:
  - test: workerbee_tp01_01_rand_01
    tp: TP-workerbee-01.01               # 可选；缺省由 case 名解析
    configs: [cfg_wide]                  # 可选覆盖 defaults
    seeds: 5
    seed_base: 1                         # 可选；--seed-base 可整体覆盖
    iterations: 1                        # 可选；同一 (test, config, seed) 重复次数，查非确定性
    tags: [axi, write]                   # 可选；--tag / --exclude-tag 过滤
    retries: 0                           # 可选；覆盖 --retries
    timeout: 600                         # 可选；覆盖 --timeout
    expect: pass                         # 可选；fail 表示负向 case，判定按期望
```

未知字段直接报错（防拼写错误静默失效）；重复的 (test, config, seed, iteration) 去重并 WARN。

### 12.5 文档

- `docs/methodology.md`：层级、两级复用、分层混合、追溯链、回归 tier、签核门禁
- `docs/testcase_guide.md`：四类 case 结构、硬规则、覆盖率登记、登记流程
- `docs/formal_guide.md`：`formal/<dut>.yaml`、property 写法限制、命令面、判定语义、产物
- `docs/coverage_guide.md`：`coverage/<dut>.yaml`、covergroup 写法限制、命令面、判定语义、产物与后端契约
- `docs/gate_guide.md`：`signoff/<dut>.yaml`、四项门禁判定、waiver 写法、报告判读、CI 接法
- `docs/c_case_guide.md`：C 平台 API、自检查 C 测试与 golden、桥 hook、lint C1–C6、判定与排错、FPGA/硅后复用
- `docs/review_checklist.md`：testplan / env / code / C case / formal / coverage / signoff 七类评审清单

---

## 13. formal（已实现：S9）

用户只写 property 文件与 `formal/<dut>.yaml`；`.sby`、harness、yosys 脚本、filelist 翻译全部由 `dv formal` 生成。
完整使用手册见 `docs/formal_guide.md`。

### 13.1 真源与目录

| 内容 | 位置 | 说明 |
|---|---|---|
| property | `tests/<dut>/formal/<dut>_tp<nn>_<mm>_formal_<idx>.sv` | 模块名 = 文件名；只允许 input 端口 |
| 设置 | `formal/<dut>.yaml` | `top:` 必填；`defaults:` 与 `cases:` 可选 |
| case 清单 | `testplan/<dut>_testplan.yaml` | `method` 含 `formal` 的 testpoint 的 `cases` |
| 生成物 | `build/<dut>/<cfg>/formal/<case>/{elab.ys,elab.json,elab.log,harness.sv,<case>.sby}` | gitignore |
| 产物 | `formal/results/<run_id>/{summary.json,report.md}` + `<dut>/<cfg>/<case>/` | 每次运行独立 run_id |

`dv formal` 与 `dv regress` 相互独立：formal 不进回归路径，聚合留给 S12。

### 13.2 property 规则（预检，违反即报错）

1. property 文件只能声明一个模块，模块名 = case 名。
2. 端口方向必须是 `input`。
3. 端口名必须命中 DUT 顶层端口或内部信号（`netnames`）；数组元素写转义标识符 `\mem[0] `。
4. 端口位宽必须与 DUT 一致。
5. 至少一个端口；bmc/prove 至少一条 assert，cover 模式至少一条 cover（否则判 `error` 并跳过 sby）。
6. 不用过去采样系统函数，需要前一拍的值就写显式寄存器。

白盒观测机制：yosys 的 `read_verilog -formal -sv` 不支持 `bind`；层次引用会被静默当成隐式声明 + 越界取值（空真通过，
`multiclock on` 下还给出假反例）。因此 dv 生成 harness，用 `expose <top>` 把内部信号变成端口后接到 property 的同名 input 端口，
DUT 实例与 property 实例两侧都接线；端口名不存在时 yosys 直接报错。

### 13.3 生成形态

`.sby` 只有 `[options]` / `[engines]` / `[script]`，**没有 `[files]`**（脚本用绝对路径）。script 顺序固定：

```
read_verilog -formal -sv <defines/incdirs> <design files>
chparam -set <NAME> <VAL> <top>       # tb config params: → DUT parameter
hierarchy -top <top>
proc
expose <top>
read_verilog -formal -sv <property files> <harness.sv>
prep -top dvstack_formal_top
select -assert-any t:$check            # 零断言守卫
```

filelist 翻译：`+define+X=V` → `-DX=V`、`+incdir+<dir>` → `-I<dir>`、文件改写为绝对路径；`-v` / `-y` 与其它未知选项报错。
tb config `defines:` 合并进同一组 `-D`，与 design define 冲突即报错（复用 S6 `define_conflicts`）。
formal 不编译 tb / UVM / wrapper / tests。

引擎：bmc/cover → `smtbmc z3`；prove → `smtbmc z3` + `smtbmc --induction z3`（只挂归纳引擎会得到 `unknown`）；
`--engine pdr` → `abc pdr` + `aigsmt z3`，只允许 prove。默认单时钟，`--multiclock` 才加 `multiclock on`。

### 13.4 判定

status ∈ `proved` / `bounded_pass` / `cex` / `cover_reached` / `cover_unreached` / `unknown` / `timeout` / `error`；
`verdict = (status == expect)`，`expect` 默认按 mode（bmc→`bounded_pass`、prove→`proved`、cover→`cover_reached`），
可在 `formal/<dut>.yaml` 的 `cases:` 里覆盖（负向用例 `expect: cex`）。退出码：全部 `verdict=ok` 为 0，否则 1。

`bounded_pass` 只是 depth 内无反例，**不等于证明**；报告固定写明这一点，并列出每个 case 的全部 assume 供人工确认没有过约束。

### 13.5 空真防线

1. sby 脚本末尾 `select -assert-any t:$check`（yosys 0.71 的立即断言是 `$check` 单元）。
2. dv 预检按 mode 要求至少一条 assert / cover。
3. 端口映射校验（方向 / 名字 / 位宽）。
4. 报告列出全部 assume。
5. 反例与 cover trace 以绝对路径给出，`dv wave --file <vcd>` 打开；不自动重放。

---

## 14. coverage（已实现：S8）

采集与收敛分开：`dv build/run/regress --cov` 只负责让每个 run 落一份原生 DB；合并、scope、testplan 对账、阈值与报告由 `dv coverage` 完成，不改 S7 的 pass/fail 判定。
完整使用手册见 `docs/coverage_guide.md`。当前只实现 Verilator；VCS / urg / UCIS 按后端契约占位。

### 14.1 真源与目录

| 内容 | 位置 | 说明 |
|---|---|---|
| 设置 | `coverage/<dut>.yaml` | `scope` / `exclude` / `thresholds`；未知键报错，缺省 scope `[design]`、code 阈值不判定、functional 100 |
| 登记 | `testplan/<dut>_testplan.yaml` | `coverage: [cg_<dut>_tp<nn>_<mm>[.<coverpoint>]]`（S2 schema，不改） |
| 构建变体 | `build/<dut>/<cfg>/cov/` | 独立 `files.f` / `obj_dir` / `.build_stamp` / `dvstack_cov.cpp` / cov 版 `dvstack_exit.sv` / `build.log` |
| per-run DB | `regress/results/.../<test>_s<seed>/coverage.dat` | 仿真写出，dv 只读不改写 |
| 产物 | `coverage/results/<run_id>/{merged.dat,scoped.dat,coverage.info,annotate/,summary.json,report.md}` + `coverage/results/history.jsonl` | `run_id = <dut>_cov_<YYYYMMDD>_<hash6>`，hash 取 dat 路径/mtime/size + scope/exclude + dvstack 版本 |

### 14.2 数据通路

dv 自己解析 `.dat`（`C '<payload>' <count>`，字段 `\x01` 分隔、键值 `\x02` 分隔，每个字段前都带分隔符），把 `f` 归一化为 repo 相对 POSIX 路径后作为 point key 合并（同 key 计数相加）；
写回时补回字段前分隔符，否则 `verilator_coverage` 的 `--annotate` / `--write-info` 找不到源文件行。`verilator_coverage` 一律以 repo root 为 cwd 调用。
dv 的统计、阈值与 testplan 关联不依赖 `verilator_coverage` 的文本输出——`--report` 只有文本且不能按文件过滤，而签核必须把 UVM 源排除在统计外。

scope 分类：`design` / `components` 按 filelist 展开逐文件精确匹配，`tb` / `tests` / `uvm` / `uvm_lib` 按目录前缀，其余为 `other`；`uvm` 与 `uvm_lib` 永不计入。
functional 点取自全量合并（只去掉 uvm / uvm_lib），不按 design scope 过滤，否则 tb 里的 covergroup 会误报缺口。

### 14.3 testplan 对账

- covergroup 点：组名取 `page`（`v_covergroup/<name>`），class 内 covergroup 名字被 Verilator 改写成 `__vlAnonCG_<name>`，归一化时去前缀；coverpoint / bin 从 `h` 里组名之后取（`per_instance` 时 `h` 带实例层次前缀），bin 优先取 `bin` 字段。
- user 点（带 label 的 `cover`）：`(label, "", label)`。
- 组名不做命名规范校验：不规范的组名不会被 testplan 命中，落到"未登记"而不是被静默丢弃。
- 条目写 covergroup 全名时匹配该组全部 coverpoint；写 `组.coverpoint` 时只匹配该 coverpoint。
- 登记了但没有对应点 → **缺口**（阻断）；有数据但没登记 → **未登记**（warn，不阻断）。

### 14.4 判定

`verdict = 所有 code 阈值达标 且 functional 达标 且 无缺口`，退出码 0 / 1。code 按 `t` 分 line / toggle / branch / expr，`count > 0` 记 covered，阈值 `null` 不判定；
functional 命中率 = 命中 bin / 登记条目匹配到的 bin 总数。构建期 `%Warning-COVERIGN`（coverpoint 引用外层 class 成员导致整组被忽略）从 cov 变体的 `build.log` 收集进报告，是唯一能可靠发现 functional coverage 静默失效的地方。
跨 config 合并要显式 `--all-configs` 并给 warn（不同 `params` 的点集不同，分母不可比）。waiver 属 S12。

### 14.5 采集与退出路径

`--cov` 默认关闭，不带时编译/运行路径与 S6/S7 一致。打开时：编译追加 `--coverage` 与 `dvstack_cov.cpp`（helper 与 `--coverage` 同进同出，否则 `VerilatedCov::write` 链接失败）；
运行追加 `+DV_COV=<run_dir>/coverage.dat`。Verilator 5.050 三条退出路径行为不同——正常 `$finish` 由 main 写 `coverageFilename()`、`$fatal` 不跑 `final` 只跑 exit 回调、`final` + DPI `_exit` 绕过一切回调与 main 写出——
因此 dv 在 cov 版 `dvstack_exit.sv` 的 `initial` 里 `dvstack_cov_register(path)`（设 `coverageFilename` + 注册 `Verilated::addExitCb`），并在**同一个 `final` 里、`_exit` 之前**显式 `dvstack_write_coverage(path)`，三条路径都落盘且不会污染仓库根。

### 14.6 后端契约

`Backend` 新增：`coverage_supported` / `require_coverage()`、`coverage_build_args(build_dir)`、`coverage_sources(top)`、`coverage_plusarg(path)`、`coverage_db(run_dir)`、
`coverage_points(db_paths, root)`（原生 DB → dv 归一化点列表）、`coverage_merge(points, out)`（dv 点列表 → 原生 DB 形态）。Verilator 实现全部成员；其余后端继承基类，`--cov` 与 `dv coverage` 直接报"未实现覆盖率收敛"。

---

## 15. signoff gate（已实现：S12）

`dv gate` 是**纯检查器**：只读 regress / formal / coverage 的已有 `summary.json`、testplan 与 `signoff/<dut>.yaml` 做判定，不重跑、不改写任何被读取的产物。
完整使用手册见 `docs/gate_guide.md`。

### 15.1 真源与目录

| 内容 | 位置 | 说明 |
|---|---|---|
| 设置 | `signoff/<dut>.yaml` | `tier`（smoke / nightly / weekend，缺省 nightly）、`gates`（缺省四项全开）、`waivers`；未知键报错，文件不存在按缺省运行 |
| 读取（不改写） | `regress/results/<run>/summary.json`、`formal/results/<run>/summary.json`、`coverage/results/<run>/summary.json`、`testplan/<dut>_testplan.yaml`、`regress/testlists/<dut>_<tier>.yaml` | 判定前后 sha256 不变 |
| 产物 | `signoff/results/<run_id>/{summary.json,report.md}` + `signoff/results/history.jsonl` | `run_id = <dut>_gate_<YYYYMMDD>_<hash6>` |

### 15.2 数据源选择

- regress：最近一次 `testlist.dut` 与 `testlist.tier` 都匹配的 run（按 `started_at`）；formal / coverage：最近一次 `dut` 匹配的 run。
- `--regress / --formal / --coverage` 显式指定 run id；显式 regress run 的 dut/tier 与本次判定不符即报错（防止拿 smoke 结果签 nightly）。
- 数据源缺失即 FAIL，不静默跳过；这类项（`kind: source`）与 testlist 陈旧项（`kind: stale`）**不可 waiver**。

### 15.3 四项判定

- **regress**：`testlist.sha256` 必须等于当前 testlist 文件的 sha256（否则 `stale`）；任一 job `verdict != ok` → 按 testpoint 汇总（`bad_job`）；每个含 `dir`/`rand`/`c` 方法的 P0/P1 testpoint 至少一个 `verdict=ok` 的 job（`tp_uncovered`）。只含 `formal` 的 testpoint 不在回归里要求，由 formal 门禁核对。
- **coverage**：`code.<type>.ok == false` → `code:<type>`；`functional_ok == false` → `functional`；`gaps` 每条 → `gap:<条目>`；P0/P1 testpoint 登记的条目不在 `functional` rows 或 `hit != total` → 该条目名（`cov_item`，已进 `gaps` 的条目不再重复报）。
- **formal**：testplan 没有 `method` 含 formal 的 testpoint → `na`；有 formal testpoint 但没有 formal run → FAIL；case 不在 run 里 → `formal_missing`；`verdict != ok` → `formal_case`；`status ∈ {bounded_pass, unknown}` 且 `expect_explicit == false` → `formal_undeclared`。
- **review**：每个 testpoint 的 `status` 必须合法且 ≥ `reviewed`（`draft` / 未知值都不达标）；不回写 testplan（`signed` 由人改）。

### 15.4 waiver

`signoff/<dut>.yaml` 的 `waivers` 每条必填 `id / gate / item / reason / owner / approved_by / expires`（`ticket` 可选）；`id` 唯一、`gate` 必须在四项内、`expires` 必须能解析为日期、未知键报错。
匹配条件是 `gate` + `item` 都相同；`expires < today` 即失效——它引用的不达标项**仍然 FAIL**，报告标"已过期"；没有任何不达标项引用的 waiver 报 warn（僵尸 waiver）。

| gate | item 形态 |
|---|---|
| regress | testpoint id（数据源缺失是 `regress:<tier>`、陈旧是 `regress:<testlist 路径>`，两者不可 waiver） |
| coverage | 条目名 / `code:<type>` / `functional` / `gap:<条目>` |
| formal | case 名 |
| review | testpoint id |

### 15.5 判定与退出码

门禁 `status`：`pass`（无不达标项）/ `waived`（有不达标项但全部被有效 waiver 抵消）/ `fail`（存在未被抵消的不达标项）/ `na`（不适用）。
`verdict = 所有已启用门禁 ∈ {pass, waived, na}`，退出码 0 / 1；`--list` 只打印数据来源与判定项、不写产物、退出码 0。
`summary.json` 记 `gates.<name>.{status,note,source,items[{item,kind,detail,waiver,waived,waiver_expired}]}`、`waivers[…{used,expired}]`、`warnings`、`verdict`。

### 15.6 formal `expect_explicit`（加性）

`formal/plan.py:case_settings()` 记 `expect_explicit`（该 case 的 `expect` 是否写自 `formal/<dut>.yaml` 的 `cases.<case>.expect` 或 CLI 覆盖，而非按 mode 缺省），并写进 formal `summary.json` 的每条 result。S9 判定语义不变；旧 run 没有该字段时按 `false` 处理（保守）。

---

## 16. C 辅助 case（已实现：S5）

两条用途：C golden model 经 DPI-C 挂进 scoreboard；自检查 C 测试经框架状态寄存器回报 PASS/FAIL。完整手册见 `docs/c_case_guide.md`，spike 结论见 `.agent/spike-verilator-dpi-c.md`。

### 16.1 真源与目录

| 内容 | 位置 | 说明 |
|---|---|---|
| C 平台 API | `src/dvstack/hdl/c/dvstack_c_plat.h` | 唯一契约：`dv_write32` / `dv_read32` / `dv_status` + `DV_STATUS_*` + `DVSTACK_C_API`（C linkage 宏） |
| 仿真侧平台实现 | `src/dvstack/hdl/c/dvstack_c_plat.c` | pthread 线程 + 互斥量/条件变量请求槽位 + 入口分发；DPI 可见符号全部 `DVSTACK_C_API` |
| 桥基类 | `src/dvstack/hdl/uvm_lib/c/dvstack_c_bridge_base.sv` | UVM 组件，4 个用户 hook |
| 控制基类 | `src/dvstack/hdl/uvm_lib/c/dvstack_c_ctrl_base.sv` | 纯虚基类 + class 作用域静态句柄 `handle` / `get()` / `set()`；**不含 DPI import** |
| 用户 C 源 | `c_cases/<dut>/{common,golden,selftest/<case>/<case>.c}` | 入口 `int <case>_main(void)` |
| 跨 dut 复用驱动 | `c_cases/_shared/**`（S11） | 只在 `c_cases/<dut>` 存在时参与编译；不得定义 `_main` 入口（lint C7） |
| 用户 SV 侧 | `tests/<dut>/c/<case>.sv`、`tb/<dut>/env/<dut>_pkg.sv` | case 把 agent 设 passive；env 建 `<dut>_c_bridge` 并赋 `cfg` |
| 生成物 | `build/<dut>/<cfg>/{dvstack_c_ctrl_pkg.sv,dvstack_c_ctrl_bind.sv,dvstack_c_dispatch.c}` | 只在 `c_cases/<dut>/` 存在时生成 |

`c_cases/<dut>/` 不存在时：不生成任何 C 相关文件、不编译任何 C、`files.f` 与没有 C 辅助 case 时一致（`c_cases/_shared/` 也一并不参与）。

### 16.2 机制：C 线程 + SV 轮询桥

Verilator 5.050 不支持在 `export "DPI-C" task` 里消耗仿真时间（`%Error-UNSUPPORTED`，`-Wno-UNSUPPORTED` 无效），而 package 级 DPI import 即使从不调用也强制链接符号、class 级 import 是语法错误。因此：

- C 测试跑在独立 pthread 里；`dv_write32` / `dv_read32` 把请求投进互斥量 + 条件变量槽位后阻塞；
- SV 桥每拍（`wait_tick()`）poll 一次，用用户 hook 完成耗时的总线事务，再 `done(rdata)` 唤醒 C 线程；C 永不回调 SV；
- 桥在 `run_phase` 里自己 raise/drop objection；C 线程结束后把状态写进 `dvstack_metrics::c_status`；
- uvm_lib 里**不出现任何 DPI import**（否则没有 `c_cases/<dut>` 的仓库链接失败），import 全部放在 `dv build` 生成的 `dvstack_c_ctrl_pkg.sv`；
- 实现类必须由类内静态工厂 `create()` 构造（模块作用域 `new()` 会静默构造基类，`new pkg::cls()` 直接报错）；句柄必须是 class 作用域静态（从未赋值的 package 变量会被常量折叠成 `VlNull`）。

### 16.3 桥 hook 与判定

`dvstack_c_bridge_base` 的用户 hook：`wait_ready()`（启动 C 线程前的等待，默认不等）、`wait_tick()`（一拍的长度，缺省 `#1`）、`c_write32(addr,data)`、`c_read32(addr,output data)`。入口名在 `build_phase` 里由 `cfg.test_id` 推出（`{test_id}_main`），case 文件不需要引用入口符号。

判定：`dvstack_metrics::c_status`（-1 未回报 / 0 RUNNING / 1 PASS / 2 FAIL）由 `dvstack_base_test::report_phase` 折进 PASS/FAIL——`c_status == FAIL` → FAIL；case 名 kind 为 `c` 且 `c_status != PASS` → FAIL（"c case 未回报状态"）；`result.yaml` 加 `c_status:` 行，`DV_RESULT` 行格式不变。`flow/run.py` 另做一道独立检查：case 文件在 `tests/<dut>/c/` 下而 `result.yaml` 的 `c_status` 不是 1 时强制 FAIL（不依赖 SV 按名字识别）。

### 16.4 编译挂接与后端契约

- `flow/csrc.py`：`c_sources(root, dut) -> (sources, headers, include_dirs, cases)`（sources = `c_cases/<dut>/**/*.c` + `c_cases/_shared/**/*.c`（S11）+ 包内 `dvstack_c_plat.c`；headers 同理含 `_shared`；include 目录 = `common` → `_shared` 根 → `_shared` 下含 `.h` 的子目录 → 各 `selftest/<case>/` → 包内 `hdl/c`，去重保序）、`dispatch_source(cases)`、`ctrl_pkg_source()`、`ctrl_bind_source(top)`。
- `dv build`：C 源**走编译命令行参数、不进 `files.f`**；C 源与头文件都进 `.build_stamp`（改 C 代码或头文件触发重编）。
- `Backend` 新增 `c_supported` / `require_c()` / `c_build_args(sources, include_dirs)`；Verilator 实现为 `[<每个 .c>, "-CFLAGS", "-I… -pthread", "-LDFLAGS", "-pthread"]`，VCS 同形**未验证**，其余后端报"未实现 C 辅助 case"。不新增 toolchain 组、不校验 C 编译器版本。

### 16.5 lint 规则（`dv lint` 的 `lint_c_cases`，ERROR 阻断 build）

| # | 规则 | 级别 |
|---|---|---|
| C1 | `c_cases/` 下 include 仿真器头（`verilated*.h` / `svdpi.h` / `vpi.h` / `uvm_dpi.svh`） | ERROR |
| C2 | `c_cases/` 下定义 `main` | ERROR |
| C3 | `selftest/<case>/`：目录名必须是本 dut 的 c case、`<case>.c` 定义 `int <case>_main(`、`tests/<dut>/c/<case>.sv` 存在 | ERROR |
| C4 | `import "DPI-C"` 只允许在 `tb/<dut>/**` 与 `tests/<dut>/c/**` | ERROR |
| C5 | `golden/` 下的 C 文件没有任何函数被 `tb/<dut>/` import | WARN |
| C6 | DPI 可见符号（tb import 的函数与 `<case>_main`）缺 C linkage | ERROR |
| C7 | `c_cases/_shared/` 下定义 `_main` 入口（入口只属于 `selftest/<case>/`） | ERROR |
| — | `tests/<dut>/c/<case>.sv` 没有对应 `selftest/<case>/<case>.c` | ERROR |

`_shared` 参与 C1 / C2 / C6 / C7，不参与 C3（入口与 case 的对应关系）与 C5（`golden/` 未被 import）。

### 16.6 边界

不做 SystemC/TLM 桥（只写说明）；不生成 C 代码、不引入 C 侧构建系统；不做 C 侧覆盖率与随机；不按 case 编译 C 源；不规定 golden 函数签名；不要求 DUT 提供状态寄存器（S11 再映射到真实 CSR）。`_shared` 只做"同一仓库内跨 dut 复用"，不跨仓库、不做 C 侧包管理。平台层用 pthread，**Windows/MSVC 不支持**。

---

## 17. 寄存器模型接入（已实现：S3b）

**模型来源**：`dv` **不编译寄存器描述**（`.rdl` 等留在仓库里只作文档），只读入外部工具已经生成好的 `uvm_reg` 包。因此不引入 SystemRDL 编译器、不新增 toolchain 组，也不限定生成器（peakrdl-uvm、IP-XACT 导出等都行）。

### 17.1 真源与目录

```
<user_repo>/
├── ral/*.sv                    # 外部生成的 uvm_reg 包，按文件名排序编译
├── ral/<dut>.rdl               # 可选：描述原件，只作文档
├── tb/<dut>/env/<dut>_pkg.sv   # adapter + <dut>_ral 组件，env 在 active 时创建
└── tests/<dut>/**/<case>.sv    # case 直接用模型读写寄存器
```

`files.f` 顺序：uvm → uvm_lib → component → design → **ral** → tb → tests → tb config defines；没有 `ral/` 目录就不生成该段。

### 17.2 骨架

- `dvstack_ral_base`：`build_phase` = `create_model()` → `create_adapter()` → `lock_model()` → `default_map` → `model.reset()`（null 即 fatal）；`connect_phase` = `get_sequencer()` → `set_sequencer()` → `set_auto_predict(1)` → backdoor 分支 → `apply_mapping()`。非 hook 工具 `set_map_endianness(blk, endian, byte_addressing=1)`。
- `dvstack_reg_adapter_base #(BUS_TXN)`：`provides_responses = 0`、`supports_byte_enable = 0`；`reg2bus`/`bus2reg` 固化（含 `$cast` 类型检查），用户只实现 `create_txn(rw)` / `fill_op(txn, rw)`。

### 17.3 机制约束

| 事项 | 约定 |
|---|---|
| 响应通路 | `provides_responses = 0` 时 `uvm_reg_map` 对 **driver 拿到的同一个 item** 调 `bus2reg`，故 `drive_item(req)` 必须把读数据与错误写回 `req`；骨架 driver 基类不变 |
| `end` event | `perform_accesses` 等 item 的 `end` event，它由 `finish_item` 里的 `end_tr()` 触发，依赖 sequencer 的 auto item recording——**不要** `disable_auto_item_recording()`，否则 frontdoor 挂死 |
| map 字节序 | 生成器常给 `UVM_NO_ENDIAN`（peakrdl-uvm 就是），1800.2 下任何物理地址计算都报 `MAPNOENDIANESS` 并把寄存器塌到同一地址；在 `create_model()` 里 `lock_model()` 之前调 `set_map_endianness()` |
| backdoor | `uvm_hdl_*` 走 DPI；`Backend.hdl_backdoor_supported` 为 false 时 `dv build` 追加 `+define+DVSTACK_NO_HDL_BACKDOOR`，`backdoor=1` 的组件在 `connect_phase` 直接 `UVM_FATAL`（不静默退化成 frontdoor）。Verilator false、VCS true（未验证） |
| 预测 | 只用 auto-predict，不引入 predictor；总线错误（`UVM_NOT_OK`）时 UVM 跳过预测并发 `PREDICT_NOK` warning，镜像值不变 |
| 复用 scoreboard | adapter 造的事务与手写序列的事务走同一条 driver → `exp_ap` / monitor → scoreboard 通路，模型读写同样被影子模型与 C golden 比对 |

### 17.4 lint

`import <name>_pkg::*;` 放行 `dv.toml` 的 duts、框架包（`uvm`/`dvstack`）、`ral/*.sv` 的文件名词干与 `dv.lock` 里已加载组件目录下的 `*_pkg.sv` 词干（§18），其余记 WARN。不新增 lint 规则。

### 17.5 边界

不编译 `.rdl` / IP-XACT；不做寄存器模型与 design 的自动一致性检查；不做 backdoor 在 Verilator 上的替代实现；不规定生成器与包名。手册 `docs/ral_guide.md`；例子在 `examples/ref_subsystem`（`ral/refsub_ral_pkg.sv` + `TP-refsub-05.01`）。

---

## 18. 协议 VIP 接入（已实现：S3c）

框架随 wheel 提供两个最小 VIP，用户按需加载；VIP **只依赖 `uvm_pkg`**（不 import `dvstack_pkg`），接入一律靠 tb 侧的 `dvstack_vip_adapter`。

### 18.1 真源与目录

```
src/dvstack/hdl/vip/
├── apb/    dvstack_vip_apb_if.sv  dvstack_vip_apb_pkg.sv  apb.f  README.md
└── axi/    dvstack_vip_axi_if.sv  dvstack_vip_axi_pkg.sv  axi.f  README.md
```

`components.yaml` 登记为 `kind: vip`（§4.2），`filelist` 是 package 内路径；`dv.toml [components].load` 写组件名，
`dv sync` 校验 filelist 存在并写进 `dv.lock`（`kind`/`version`/`path` 相对包目录/`filelist`，**不拉取、不记 sha256**），
`dv build` 在 uvm_lib 之后、design 之前生成 `# component <filelist 名>` 段（相对路径按 filelist 所在目录改写为绝对路径）。
未加载的组件不进 filelist。

### 18.2 两个 VIP

| 组件 | 内容 | 响应约定 |
|---|---|---|
| `vip.apb` | `apb_txn`（`write`/`addr`/`wdata`/`rdata`/`slverr`）、`apb_sequencer`、`apb_driver`、`apb_monitor`、`apb_agent`（`vif` + `active`，passive 只建 monitor） | driver 在 access 握手那一拍把 `prdata`/`pslverr` 写回同一个 item，可直接配 `dvstack_reg_adapter_base #(apb_txn)`；monitor 在 `psel && penable && pready` 发一笔到 `ap` |
| `vip.axi` | `axi_txn`（`is_write`/`id`/`addr`/`len`/`size`/`burst`/`data[]`/`strb[]`/`resp`/`rresp[]`/`completed` + `alloc_beats()`/`wait_done()`）、`axi_master_driver`、`axi_slave_responder`、`axi_master_agent`、`axi_slave_agent`、`axi_single_seq` | master：请求发出后**立即 `item_done()`**，响应异步填回 item 并置 `completed`，`max_outstanding` 控制并发，完成时 `ap` 发布；slave：内存模型（`mem_base`/`mem_size`/`resp_latency` + backdoor `write_word`/`read_word`/`fill`），按接受顺序回响应，越界与 `WRAP` 回 `SLVERR` 且不改内存，完成时 `ap` 发布 |

### 18.3 机制约束

| 事项 | 约定 |
|---|---|
| 位宽 | 固定：APB 地址/数据 32 位；AXI4 ID 4 位、地址 32 位、数据 32 位。interface 不带 parameter，改位宽 = 改 VIP 源码 |
| 信号面 | AXI4 只有 id/addr/len/size/burst/valid/ready、wdata/wstrb/wlast、rdata/rresp/rlast、bresp；不含 prot/cache/qos/region/lock/user |
| 观测 | 不做独立 passive monitor；master driver 与 slave responder 各带 `ap`，在事务完成时发布。`active = 0` 时 agent 不建任何子组件，SoC 级被动监视在 tb 侧用 `dvstack_monitor_base` |
| 响应顺序 | slave 按接受顺序回响应（每 ID 天然保序），不做跨 ID 乱序；master 的 B/R 按 ID 配对 |
| 接入 | `vip.ap → adapter.analysis_export`、`adapter.ap → sb.act_imp`；连接必须写在 `connect_extra()`（`drv`/`rsp` 在 agent 自己的 `build_phase` 才创建） |
| 期望通路 | 序列先写 `sb.exp_imp` 再起 item 序列；`dvstack_scoreboard_base` 是 in-order FIFO，多笔在途时只把同方向的相邻事务合成一批，否则完成顺序与期望顺序不一致 |

### 18.4 lint

- `import <name>_pkg::*;` 额外放行 `dv.lock` 里已加载组件目录下的 `*_pkg.sv` 词干（vip 用包目录作 base）；未加载的组件包仍记 WARN。
- `dv lint filelist` 增加组件 filelist 检查：复用 design filelist 的规则（禁绝对路径与 `..`、路径必须存在、只允许 `+define+`/`-define`/`+incdir+`/`-v`/`-y`），基准是 filelist 所在目录，错误前缀 `component <name>:`。

### 18.5 边界

不引入三方 VIP；不做 AXI4 passive monitor / 协议检查器 / 跨 ID 乱序响应 / sequence 库；不做组件 `depends` 与 lock 版本陈旧检查；不改 `dvstack_vip_adapter`。
手册 `docs/vip_guide.md`；例子在 `examples/vip_minimal`（dut `vipdemo`：APB3 master → 寄存器、AXI4 master → 从口 RAM、AXI4 slave → 主口 copy engine）。

---

## 19. SoC 级复用（已实现：S11）

形态：**激励全部来自软件**（自检查 C 测试经 `dvstack_c_bridge_base` 的 `c_write32` / `c_read32` 访问 MMIO），DUT 的每条通路只做被动观测，
一条联合检查器把配置、存储端口、DMA 描述符链与中断线串起来判一致性。手册 `docs/soc_guide.md`；例子 `examples/soc_minimal`（dut `socdemo`）。

### 19.1 框架侧新增

| 内容 | 位置 | 说明 |
|---|---|---|
| act-only 检查基类 | `src/dvstack/hdl/uvm_lib/checker/dvstack_checker_base.sv` | package scope `` `uvm_analysis_imp_decl(_chk) ``；`act_imp` → `write_chk(t)` → `dvstack_metrics::inc_compared()`，`check(t)` 为 0 则 `inc_mismatch("CHECK")` + `uvm_error`（带 `item_str(t)`）；hook `check(t)` / `item_str(t)` |
| 共享 C 目录 | `c_cases/_shared/`（§16.1） | 跨 dut 复用的驱动；仅当 `c_cases/<dut>` 存在时参与编译；lint C7 禁止在此定义 `_main` 入口 |

`dvstack_scoreboard_base` 是 in-order 期望队列，被动观测没有序列写期望（`exp_q` 空 → `NO_EXP` mismatch），所以 SoC 层用 `dvstack_checker_base`；两者互不影响，既有示例行为不变。

### 19.2 机制约束

| 事项 | 约定 |
|---|---|
| 软件侧 | 不引入 CPU / ISA 模型；软件 = 自检查 C 测试，经桥的 MMIO hook 访问 DUT |
| 中断 | **C 侧轮询状态寄存器**（`STATUS` / `IRQ_PEND`）+ SV 侧被动 IRQ monitor 计数比对；不用"SV 读 hook 阻塞等中断"，同一份 C 代码在硅后行为不变 |
| 观测通路 | 全部被动（`cfg.is_active = 0`）：APB 用 `vip.apb` 的 passive agent（`apb_agent.active = 0`），其余通路用 tb 自写 `dvstack_agent_base #(T,T)` + `dvstack_monitor_base #(T)` |
| 观测点 | 走 DUT **顶层输出端口**，不用 bind / 层次引用（Verilator 友好） |
| 观测事务 | 多种观测统一成一种事务（`kind` 字段），进同一个 `act_imp`；APB 经 `dvstack_vip_adapter` 转换 |
| 期望来源 | 由观测推演（影子寄存器 + 影子存储 + 描述符链状态机 + IRQ 计数），不靠序列登记 |
| 收尾检查 | tb 侧不得覆盖 `report_phase`（`dv lint` 禁止），所以由 case 的 `run_test_sequence()` 在 C 线程回报 `c_status` 后调检查器的 `final_check()` |

### 19.3 边界

不做 CPU / ISA 模型、不做 riscv-dv / Spike lockstep；不做 AXI4 SoC 通道；不做 SoC 级 formal / coverage / gate 数字；不做多 dut 仓库（`[[design]]` 与 `ral/` 都是仓库级全局编译）；不做 C 侧构建系统；不改 `tb/soc/` 脚手架目录。

