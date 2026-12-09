# DvStack 验证框架规范

> 状态：S2 as-built（2026-12-02）；每实现完一个 story 更新
> 能力声明分三档：**已定义**（本文有 schema/约定）/ **已实现**（代码落地）/ **已验证**（有运行证据）。下文每项标注当前档位。

---

## 1. 复用什么 vs 自己写什么

| 关注点 | DvStack（framework，pip wheel） | user repo（`dv init` 生成） |
|---|---|---|
| RTL / design 仓库 | 不含；规定 design 仓库契约（§4.3）并提供契约骨架模板 | 不拷贝 RTL；`dv.toml` 登记设计仓库，`dv sync` 导入到 `.dv/designs/` |
| testbench 骨架 | `hdl/uvm_lib/`：base_test / base_env / base_sequence / scoreboard_base / coverage_base，hook-only 扩展 | `tb/<dut>/`：top、wrapper、env、DUT 专属 agent、config |
| 协议 VIP | `hdl/vip/<proto>/`：可选组件，用户按需加载 | 无（通用协议一律用 framework vip） |
| 宏行为模型 | `components.yaml` 登记，`dv sync` 拉取 | `.dv/components/`（gitignore） |
| 工具版本 | `toolchain.yaml` 规定，`dv` 校验 | 遵守，不覆盖 |
| 流程 | `src/dvstack/`：init / sync / lint / build / run / regress / coverage / gate | `Makefile` 薄封装转调 `dv` |
| testcase / testplan / c_cases | 提供 schema、ID 方案、检查 | `tests/` `testplan/` `c_cases/` `regress/testlists/` 全部用户编写 |
| 追溯链 | 提供 ID 规则与 lint | testplan ID → case → coverage 由用户仓库承载 |
| skills / docs | `skills/` `docs/` | 无 |

原则：framework 是流程与约束，不含任何 DUT 信息；user repo 不拷贝 framework 内容，通过 `dv.toml` 钉版本。

---

## 2. framework 仓库目录

所有随包内容在 `src/dvstack/` 内（HDL/模板/YAML 作为 package data 随 wheel 安装，用 `importlib.resources` 定位）；根目录只放 docs、tests、.agent。

```
DvStack/
├── pyproject.toml              # name dvstack, script dv；package data: hdl/** templates/** *.yaml
├── Makefile                    # install / test / package
├── docs/framework_spec.md      # 本 spec
├── docs/methodology.md  testcase_guide.md  review_checklist.md
├── tests/                      # framework 自测（unittest）
├── examples/minimal/           # 骨架最小可运行示例（不随 wheel 打包；S6 flow 的首个验证对象）
├── .agent/CONTEXT.md           # plan-s1/s2/s3、spike 报告
└── src/dvstack/
    ├── __init__.py  cli.py  init.py  testplan.py
    ├── flow/                    # S6：config / toolchain / sync / lint / filelist / build / run + backends/
    ├── toolchain.yaml          # §4.1
    ├── components.yaml        # §4.2
    ├── hdl/
    │   ├── uvm_lib/           # 强约束骨架（§6）：dvstack_pkg.sv、base/ agent/ scoreboard/ coverage/ vip/ clk_rst/、uvm_lib.f、README.md
    │   ├── vip/README.md       # 协议 VIP（可选组件，S3c）
    │   └── rtl_wrap/           # wrapper/bind 模板（S4）：wrap.sv.tmpl、bind.sv.tmpl、README.md
    └── templates/
        ├── project/            # user repo 脚手架（§3）：layout.yaml、dv.toml.tmpl、Makefile.tmpl、_meta/
        ├── tb/                 # tb 脚手架：<dut>_if / _pkg / _top / <dut>_tb.f（§3）
        ├── design/             # design 契约骨架（§4.3）：REPO.dv.f、deps.yaml、README.md
        ├── testplan/           # testplan 模板（§12）
        ├── testlist/           # smoke testlist 模板（§12.4）
        └── testcase/           # dir/rand/c/formal case 骨架（只实现 hook）
```

档位：目录与打包 **已实现**（S1）；`dv --version` / `dv init` **已验证**（干净 venv 装 wheel 后生成 demo）；`hdl/uvm_lib` 骨架 **已实现并在 Verilator 上验证**（S3，`examples/minimal` PASS/FAIL 路径）；`flow/`（sync/lint/build/run/wave）**已实现并在 Verilator 上验证**（S6；VCS backend 命令已实现但**未验证**）；`regress/`（testlist 展开 + 并行调度 + 结果库 + triage）**已实现并在 Verilator 上验证**（S7；VCS 未验证）；`rtl_wrap`（wrapper/bind 模板 + 示例 + 接入指南）**已实现并在 Verilator 上验证**（S4；VCS 未验证）；skills/ 待 story 认领后创建。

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
├── c_cases/<dut>/
│   ├── common/            # 公共头、linker/startup
│   ├── golden/            # DPI-C golden
│   └── selftest/<test_id>/ # 自检查 C 测试
├── formal/                # property + .sby（S9）
├── regress/testlists/     # <dut>_<tier>.yaml
├── build/                 # flow 产物，gitignore
├── regress/results/       # gitignore
├── coverage/              # gitignore
└── .dv/                   # dv sync 导入产物，gitignore
    ├── components/<name>/ # 宏行为模型
    └── designs/<repo>/    # design 仓库 checkout（§4.3）
```

档位：**已实现**（`dv init` 由 `templates/project/layout.yaml` 生成，S1；tb 脚手架 if/pkg/top/filelist S3 补齐，产物在骨架上可编译可运行）；config 文件已生成示例，flow 行为 S6。

---

## 4. 版本注册表

### 4.1 toolchain.yaml（framework 内，已定义）

范围四类：**仿真器**、**波形工具**、**Python**，外加可选的 **formal**。格式由 DvStack 规定，版本值由后续开发者按现场环境填写。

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
formal:                                                                  # 可选，S9 使用
  sby:        {version: "0.71", check: "sby --version", optional: true}   # 当前可用，自带 yosys
  jaspergold: {version: "TBD", optional: true}                             # 商业 FPV，后续接入
  vcformal:   {version: "TBD", optional: true}
```

- `simulators` 的 `role`：`signoff`（签核用，缺失阻断）/ `local`（VCS 缺席时跑通流程）/ 缺省。`dv.toml` 的 `sim` 必须是其中一项。
- `formal` 整组可选：不用 formal 流程时不校验；S9 当前以 sby 跑，商业工具（JasperGold/VC Formal）后续接入同一组。
- Python 库版本由 pyproject 锁定，toolchain 只记解释器版本。不含综合工具。
- Verilator 跑 UVM 需 `verilator/uvm` fork（UVM 1800.2）；`sim = verilator` 时 **`dv sync`** 按 `simulators.verilator.uvm`（固定 commit 的 codeload tarball）拉取到 user repo `.tools/verilator-uvm/`（gitignore，不随 wheel 分发），解包后校验 `verify.file` 的 sha256，已存在且一致则跳过；编译固定 `+define+UVM_NO_DPI`。用户不可覆盖 toolchain。

### 4.2 components.yaml（framework 内，已定义）

```yaml
components:
  - name: lib.sram_model          # kind=lib：需 dv sync 拉取
    kind: lib
    version: "TBD"
    source: "TBD"                 # 开发者指定服务器 artifact 地址，当前无
    sha256: "TBD"
    filelist: sram_model.f
  - name: vip.axi                  # kind=vip：随 wheel 安装，无需拉取
    kind: vip
    version: "0.1.0"
    source: bundled
    filelist: hdl/vip/axi/axi.f
```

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
2. 按 `components.load` 对照 `components.yaml` 拉取 kind=lib 的组件到 `.dv/components/<name>/`，校验 sha256；kind=vip 只登记 package 内 filelist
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
| `dvstack_coverage_base #(T)` | `uvm_subscriber` 接口 | `sample()` |
| `dvstack_vip_adapter #(VIP_TXN, DV_TXN)` | 三方 tx 转出 `ap` | `convert()` |

三层约束：① 流程方法在基类封住（骨架类不用 `final`；模块级 `final` 块可用，`dv build` 生成的 `dvstack_exit.sv` 用它；基类 fail-loud：`build_env()` 未给 `env` 赋值则 build_phase 立即 `UVM_FATAL`），用户只实现 hook；② `dv lint`（已实现）做 6 条正则级结构检查——test 文件恰好一个类且类名 = 文件名、直接或经另一个 test 继承 `dvstack_base_test`；不覆盖 phase 方法；`run_test()` 只在 `tb/<dut>/top/<dut>_top.sv`、`$finish`/`$fatal` 禁用；不写 `$value$plusargs`/`$test$plusargs`；config_db scope 不含通配；import 非 `duts` 的 `<name>_pkg` 记 WARN——ERROR 时 `dv build` 拒绝编译；③ 结果行格式固定：

```
DV_RESULT: TEST=<test_id> CONFIG=<cfg> SEED=<seed> STATUS=<PASS|FAIL>
```

`STATUS=FAIL` 条件：`UVM_ERROR + UVM_FATAL > 0` 或 `dvstack_metrics::mismatches > 0`。`+DV_RESULT_FILE` 指定路径时同时写 yaml（test/config/seed/status/compared/mismatches/uvm_errors），regress 只解析该行判定 pass/fail。判定结果同时写入 `dvstack_metrics::exit_status`（0/1，未跑到 report_phase 为 -1），供 `dv build` 生成的 `dvstack_exit.sv` 在进程退出前使用。

传递约定：cfg / vif 用显式句柄（`env.cfg = cfg`、`agt.vif = vif`、`denv.vif = vif`），漏传立即 fatal；config_db 只用于 top → test 的 vif 分发（scope 固定 `"uvm_test_top"`，key 精确名 `clk_rst_vif` / `vif`）。`dvstack_metrics` 为静态类（一次仿真一个总结果）。

仿真器约束（Verilator 冒烟路径，spike 结论见 `.agent/spike-verilator-uvm.md`）：固定 `+define+UVM_NO_DPI`，不用 `uvm_hdl_*` backdoor；virtual interface 不与 `null` 比较；`` `uvm_analysis_imp_decl `` 放 package scope；功能覆盖率只在 VCS 采集。三方 VIP 接入方式见 README；RAL 与 VIP 导入流程分别由 S3b / S3c 实现。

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
| `dv lint` | 结构检查 6 条（基类继承、phase 覆盖、plusarg 字面量、config_db 通配等） | 已验证（S6） |
| `dv testplan check [file]` | 校验 testplan（§12.3 规则）、孤儿 case、testlist 引用；默认 `testplan/*_testplan.yaml` | 已验证（S2） |
| `dv testplan md [--out F] [file]` | 渲染 Markdown 视图（派生，不提交） | 已验证（S2） |
| `dv lint filelist` | 只检查 design 仓库 `filelists/<repo>.dv.f` 契约（§4.3 三条规则） | 已验证（S6） |
| `dv build [--dut --config]` | lint → 生成 `build/<dut>/<cfg>/files.f` → 编译（增量） | 已验证（S6，Verilator；VCS 未验证） |
| `dv run -t <test> [--config --seed --wave --timeout --build-only]` | 未编译先 build，跑单 test，解析 `DV_RESULT` 决定退出码 | 已验证（S6，Verilator） |
| `dv wave [--dut --config -t --seed]` | 打开最近一次 run 的波形（verilator→surfer；vcs→verdi） | 已实现（S6；viewer 未在 CI 验证） |
| `dv wave --run-dir <dir>` | 打开指定 run 目录的波形（回归报告里的复现命令） | 已验证（S7，Verilator + surfer） |
| `dv regress [-l <testlist>] [--tag --exclude-tag --jobs --retries --retry-all --seed-base --timeout --wave --wave-on-fail --only-failed --list --junit --all]` | 并行回归 + triage：testlist 展开、串行预 build、线程池调度、重试、失败聚类、summary/report/junit | 已验证（S7，Verilator；VCS 未验证） |
| `dv coverage` | 合并 + testplan 关联 | S8 |
| `dv gate` | 四项门禁 | S12 |

flow 产物（S6 as-built）：`build/<dut>/<cfg>/{files.f,build.log,obj_dir/,.build_stamp,dvstack_wave.sv,dvstack_exit.sv}`；`regress/results/runs/<dut>/<cfg>/<test>_s<seed>/{sim.log,result.yaml,trace.vcd|trace.fsdb}`。`dv build` 增量判定用 `.build_stamp`（files.f 内容 + 各源文件 mtime/size 的 sha256；源文件含 filelist 列出的文件与 `+incdir+`/`-y` 目录下的 HDL 文件），不变即跳过编译。波形由 `dv build` 生成的 `dvstack_wave.sv`（bind 到 `<dut>_top`，`+DV_WAVE=<path>` 才落盘）产生；本机 Verilator 缺 lz4 头，`--trace-fst` 不可用，故 Verilator 落 VCD。Verilator 后端另生成 `dvstack_exit.sv`（bind 到 `<dut>_top` 的 `final` 块）：`report_phase` 把判定写进 `dvstack_metrics::exit_status`，`final` 块在最后一拍波形落盘后 flush 并 DPI `_exit(status)`，绕开上游 5.050 在进程析构阶段因 `VlProcess::t_currentp` 悬垂导致的 heap 破坏 abort；`exit_status` 为 -1 时不介入，FAIL 仍走 `$fatal(1)`。Verilator 编译命令固定带 `--assert`（S4）：bind 的立即断言生效，断言失败即终止仿真（`%Error … Assertion failed` → `Verilog $stop`）、没有 `DV_RESULT` 行，`dv run` 判 FAIL、回归里 kind 为 `crash`；VCS 侧断言开关未验证。

回归产物（S7 as-built）：`regress/results/<run_id>/{summary.json,report.md}` + `runs/<dut>/<cfg>/<test>_s<seed>[_i<k>]/`；每次回归另往 `regress/results/history.jsonl` 追加一行（run_id、起止、jobs/ok/bad、bad_tests）。判定：kind ∈ `pass`（`DV_RESULT STATUS=PASS` 且 rc=0）/ `fail`（有 `DV_RESULT` 行但 FAIL 或 rc≠0）/ `crash`（无 `DV_RESULT` 行）/ `timeout`；`verdict = ok` 当且仅当 `kind == expect`（`expect: fail` 让负向 case 能进回归）。失败聚类签名 = `kind|首个 UVM_ERROR/UVM_FATAL 的 id|归一化消息`（数字/十六进制/路径替换为占位符）。重试默认 0，且只重试 `crash`/`timeout`（`--retry-all` 放开），每次尝试都记进 `attempts`。`--wave-on-fail` 对不符合期望的 job 用同 seed 复跑一次带波形（落 `runs/…/<job>/wave/`），两次 kind 不一致标 `nondeterministic`；`iterations > 1` 时同一 (test, config, seed) 各次结果不一致同样标 `nondeterministic`。退出码：全部 job `verdict=ok` 为 0，否则 1（build 失败、testlist 非法、lint ERROR 也为 1）。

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

- `docs/methodology.md`：层级、两级复用、分层混合、追溯链、回归 tier、签核门禁概览
- `docs/testcase_guide.md`：四类 case 结构、硬规则、覆盖率登记、登记流程
- `docs/review_checklist.md`：testplan / env / code 三类评审清单
