# S13 Agent skills（`skills/`）— 实施计划

> 状态：**已批准，已实施**（2026-12-14；as-built 与偏差见 §8）｜计划：2026-12-11
> 规范：`docs/framework_spec.md` §1（`skills / docs` 行）、§2（根目录 `skills/`）
> 依赖：S1（目录约定）、S2（testplan/ID 契约）、S3/S3b/S3c（uvm_lib / ral / vip）、S5（C 桥）、S6/S7（flow / regress）、S8/S9/S12（coverage / formal / gate）、S10/S11（示例）
> 边界：`skills/` 只在仓库根，**不随 wheel 打包**；**不新增 `dv` 子命令**；不改任何已验证的 flow / HDL 行为；skills 内只允许一个波形探针脚本（T13）——不改仓库源码与 run 产物，只允许临时目录里的转换中间文件，不联网
> 现状事实见 §2；as-built 实施后填 §8

---

## 0. 关键取舍（review 重点）

| # | 决策点 | 建议 | 备选 | 说明 |
|---|---|---|---|---|
| T1 | skills 给谁用 | 给 coding agent 在**user repo**（有 `dv.toml` 的验证仓库）里干 DvStack 的活：写 tb/case、写 testplan、跑流程、排错。内容是"硬约束 + 命令 + 最小可抄片段 + 指向 docs 的指针" | 写成 framework 贡献者指南 | framework 自身贡献已经有 `docs/framework_spec.md` + `.agent/`；user repo 侧目前没有任何 agent 可用的入口，这是 spec §1 里 `skills` 行的原意 |
| T2 | 粒度 | **4 个 skill**：`dvstack-flow`（跑流程、工具/配置/编译期报错）、`dvstack-tb`（写 tb 与 case，含 VIP/RAL/C 桥/SoC 接入）、`dvstack-testplan`（ID 契约/testlist/追溯/review）、`dvstack-debug`（仿真失败定位：log / 波形 / RTL 源码） | 1 个大 skill / 8 个细 skill | 4 个对应四类触发条件（跑命令 vs 写 HDL vs 定计划 vs 查失败），`SKILL.md` 保持短、细节放 `references/`。**边界**：flow 的排错只管"命令跑不起来/编译不过/产物缺失"，运行期 FAIL 的定位一律归 debug，避免两处重复。1 个会让 description 过宽且正文膨胀；8 个维护成本高、触发碎片化 |
| T3 | 目录形态 | `skills/<name>/SKILL.md` + `skills/<name>/references/*.md`；frontmatter 只有 `name` + `description` | 额外加 `metadata.json` / `allowed-tools` | 与本机已装 skill 一致（`documentation` / `create-plan` 只有这两项）；不加多余字段，减少跨 agent 不兼容 |
| T4 | 语言 | **skills 全部文本用英文**：frontmatter `description`、`SKILL.md` 正文、`references/` 正文 | 只 `description` 英文、正文中文 | 用户指定（2026-12-11）。仓库 `docs/` 与 spec 保持中文不变；skills 引用它们时给仓库相对路径 + 英文章节标题（必要时附中文原标题便于定位）。命令、信号名、代码片段保持原样不翻译 |
| T5 | 内容真源 | skills **派生** docs，不搬全文：每条规则标注来源（`docs/xxx.md §n`、`hdl/uvm_lib/README.md`、`flow/lint.py` 规则号） | 把 docs 全文复制进 references | 复制必然漂移；派生 + 标来源可核对，且 agent 需要细节时能顺着指针查原文 |
| T6 | 必须覆盖的硬约束 | ① `dv lint` 会阻断的项（继承 `dvstack_*` 基类、hook-only 不覆盖 phase、不直接 `run_test`/`$finish`/`$fatal`、tb 不写 plusarg 字面量、序列经 `env.vseqr`、active/passive 由 `cfg.is_active`、covergroup 命名 `cg_<dut>_tp<nn>_<mm>`、config_db 只用于 top→test 且 scope `"uvm_test_top"`、filelist 顺序、C1–C7）；② 本机 Verilator 限制（固定 `+define+UVM_NO_DPI`、vif 不与 `null` 比较、`` `uvm_analysis_imp_decl `` 在 package scope、注释不以 `Verilator` 开头、`wait()` 含函数调用会挂死、`%f` 不可用、Verilator 二进制在项目目录内运行） | 只写"先看 docs" | 这些是 agent 最容易违反、且违反后表现为难查的编译/运行期问题；写进 skill 才能在生成代码时就避开 |
| T7 | 漂移防护 | 新增 `tests/test_skills.py` 做机械校验：frontmatter 合法且 `name` == 目录名、`SKILL.md` 引用的 references 存在、references 里引用的仓库路径存在、文本中出现的 `dv <sub>` 必须属于 `dv --help` 的子命令、无绝对路径、无密钥形态字符串、**无 CJK 字符**（T4 全英文） | 不写测试 | CLI 与目录会演进；机械校验能挡住"命令名/路径写错/语言混用"这类最致命也最可判定的漂移。语义正确性靠 §5 的走查项 |
| T8 | 安装方式 | `skills/README.md` 给两种：symlink 或 copy 到 `~/.qoder/skills/`（或项目 `.qoder/skills/`）。**本 story 不加 `dv skills install`** | 现在就加子命令 | 加子命令要动 `cli.py` 与 spec §9 命令表，属于新功能；skills 本身是加性文件，先落地再评估是否需要命令 |
| T9 | 打包 | 保持 `skills/` 在仓库根、不进 wheel（`pyproject.toml` 的 package-data 只含 `src/dvstack` 下 `hdl/**`、`templates/**`、两个 yaml，天然不包含根目录） | 移入 `src/dvstack/skills/` 随包分发 | 移入要改 spec §1/§2 的目录约定，且 user repo 里 agent 仍需额外安装步骤；不划算 |
| T10 | 验收载体 | 用现有 `examples/minimal` 与 `examples/soc_minimal` 走查，**不修改示例代码** | 新建示例 | 两个示例已覆盖"骨架最小"与"被动观测 + 联合检查"两类形态，足够暴露描述与实际不符 |
| T11 | 文档同步 | 改 `docs/framework_spec.md`（§1 表格 `skills` 行、§2 目录树加 `skills/`、§11 changelog 加 S13）、`.agent/CONTEXT.md`、主计划 story 表加 S13 行与 S13 段 | 只加 skills 不改文档 | spec §2 现在写着"skills/ 待 story 认领后创建"，不改会与实际不符 |
| T12 | 不做 | VCS 仿真行为（未验证）、Windows/MSVC（平台层用 pthread）、随 wheel 分发、`dv skills` 命令、**自己写 FSDB 二进制解析**（走 `fsdb2vcd` 转换，T15）、改仓库源码或 run 产物的脚本、联网 | — | 未验证的后端写进 skill 会变成"看起来能用其实不能用"的指引。skills 内唯一允许的脚本是 T13 的波形探针；其余一律只读检查与 `dv` 命令 |
| T13 | agent 怎么解析波形 | 附一个**只读探针** `skills/dvstack-debug/scripts/wave_probe.py`：子命令 `--list`（scope 树 + 信号名/位宽/id，支持正则过滤）、`--timescale`、`--at <t>`（指定时刻取值）、`--window <t0> <t1>`（时间窗内跳变序列）、`--edges <sig>`（某信号跳变时刻）；选择器 `--scope` / `--signals` / `--level`。流式解析 + 事件数上限，结果只输出到 stdout。**reader 接口可插拔**（`list` / `at` / `window` / `edges`，对外输出与 backend 无关）：现在 FSDB 走 `fsdb2vcd` **按需转换 + 缓存**，把 scope / 信号 / 时间窗下推成 `-s` `-level` `-bt/-et`，只转需要的那一小块再交给同一个 VCD 解析器；服务器上换 FsdbReader 直读（T15 / T17）。写盘边界：不改仓库源码与 run 目录产物，只允许在临时目录写转换出的中间 VCD，默认用完删除，`--keep-converted` 可保留复查；不联网 | 只给可粘贴片段 / 走 surfer headless WCP / FSDB 直接拒绝 | 用户要求 agent 能解析 vcd、fsdb 之类的波形文件，且 **FSDB 是服务器部署后的主场景**（2026-12-11）。片段每次重写易错且不可测；探针可单测、可复用。surfer 虽有 `server` + WCP（`get_item_info` / `query_interval`），但要自实现客户端且绑 WCP version 0，脆且难测，不选 |
| T14 | debug 的职责边界 | debug **只定位、不改代码**：产出"失败类别 + 第一条错误 + 复现命令 + 嫌疑 RTL/tb 位置 + 建议下一步"。要改 tb/case 转 `dvstack-tb`，要改 RTL 走设计级 plan 审批 | debug 顺手修 bug | 定位与修改混在一个 skill 里，会让 agent 在未确认根因时就动代码；RTL 改动另有 plan 审批约束 |
| T15 | 波形格式支持矩阵 | **FSDB（服务器部署后的主场景）**：Synopsys 私有二进制，wellen / surfer 都不支持，但有两条可靠路径——Verdi `fsdb2vcd` 按需转 VCD，或 FsdbReader 库直读（取舍与分阶段见 T17）。找不到工具/库时明确报错并给环境提示（`PATH` / `VERDI_HOME` / `LD_LIBRARY_PATH`），不静默失败。**VCD（当前主验证对象）**：stdlib 流式解析，零依赖，本机有真实产物。**FST / GHW**：可选 `pywellen`（wellen 的 Python 绑定，surfer 底层同一库），缺失时明确提示并降级到 VCD-only | 自己写 FSDB 二进制解析 / 把 pywellen 写成硬依赖 / FSDB 一律拒绝 | FSDB 无公开格式，自己解析二进制等于编造能力；但"必须转 VCD"也不成立——官方 reader 库可直读。pywellen 不写进 `pyproject.toml`，要装先征得同意 |
| T17 | FSDB 走转换还是直读 | **接口按直读设计，实现分阶段**：探针定义统一 reader 接口（`list` / `at` / `window` / `edges`），对外子命令与输出格式**与 backend 无关**。现在落地 ① VCD backend（stdlib，端到端可验证）② FSDB **转换 backend**（`fsdb2vcd` 下推 `-s`/`-level`/`-bt/-et`，**带缓存**：同一波形 + 同一选择器只转一次，避免迭代查询反复转换）。服务器部署后加 ③ **FsdbReader 直读 backend** 作为 FSDB 首选，转换 backend 保留为回退（无 reader 库或版本不匹配时） | 现在就写直读 / 永远只转换 | 直读在迭代查询、体积、保真上明显更优（无中间文件、不丢 glitch/delta/strength/memory），但依赖 Verdi 路径与版本、需 C 绑定、**本机无法验证**；现在写等于交付一个没跑过的能力。转换路径能立刻落地且可用 fake converter 测。接口先统一，换 backend 不动 skill 文本与 agent 用法 |
| T16 | 验证分层：现在 vs 服务器 | **现在本机**：VCD 端到端实测（仓库内真实 trace + soc_minimal 负向 case 生成的 `trace.vcd`）；FST 若 `pywellen` 可装则实测，否则标"未验证"并实测降级提示；**FSDB 分支用 fake converter 单测**（注入一个假的 `fsdb2vcd`，产出已知 VCD），验证命令拼装、scope/时间窗下推、转换后解析衔接、找不到工具时的报错。**服务器部署后**：按 references 里的清单用真 FSDB 复验（`dv regress --wave-on-fail` → `trace.fsdb` → 探针），结果回填 as-built | 现在就要真 FSDB 验证 / FSDB 分支完全不测 | 本机无 VCS/Verdi，真 FSDB 造不出来；但命令拼装与解析衔接是可测的，fake converter 能挡住绝大多数实现错误，剩下的真机项明确列出，不假装已验证 |

---

## 1. 目标

让 agent 在 DvStack user repo 里**不读 framework 源码也能按约束干活**：知道该跑哪条 `dv` 命令、产物在哪、报错怎么查；写 tb/case 时不违反 `dv lint` 与 Verilator 限制；写 testplan/testlist 时符合 ID 与追溯契约；仿真失败时能按 log → 波形 → RTL 源码定位根因，给出可复现命令与下一步，而不是猜。

## 2. 现状事实（已核实）

- `docs/framework_spec.md:20` 表格行 `| skills / docs | skills/ docs/ | 无 |`；§2 目录树根目录只列 `docs/`、`tests/`、`.agent/`，§2 末尾档位段落写 "skills/ 待 story 认领后创建"。
- `.agent/plan-s1-repo-skeleton.md:58`："`skills/` 暂未创建（空目录不进 git，待 story 认领）"。
- 主计划 story 表为 S1–S12，**没有** skills 相关 story → 本计划提为 **S13**。
- 仓库根当前无 `skills/`、无 `.qoder/`、无 `AGENTS.md`（`ls -a` 已核对）。
- 本机已装 skill 形态：`~/.qoder/skills/<name>/SKILL.md`，frontmatter 仅 `name` + `description`（`documentation`、`create-plan` 已核对；`analyze-code` 额外带 `metadata.json`，非必需）。
- `dv` 子命令 11 个：`init sync lint build run wave formal regress coverage gate testplan`；`dv lint [structure|filelist] [--dut DUT]`（`dv --help` / `dv lint --help` 已核对）。
- 打包：`pyproject.toml` 的 `[tool.setuptools.package-data]` 仅 `toolchain.yaml`、`components.yaml`、`hdl/**/*`、`templates/**/*` → 根目录 `skills/` 天然不入 wheel。
- lint 规则真源：`src/dvstack/flow/lint.py`（`lint_structure` / `lint_design_filelist` / `lint_filelists` / `lint_c_cases` C1–C7）。
- 可派生文档 13 篇：`docs/{c_case,coverage,formal,gate,ral,reuse,soc,testcase,vip}_guide.md`、`design_onboarding.md`、`methodology.md`、`review_checklist.md`、`framework_spec.md`。
- 示例目录 6 个，其中 5 个是 dv user repo（有 `dv.toml`）：`examples/{minimal,formal_minimal,ref_subsystem,vip_minimal,soc_minimal}`；`examples/async_fifo_formal/` 是独立 formal spike，不是 dv 仓库，skills 不引用它。
- **debug 相关事实（已核实）**：
  - `dv run` 产物目录 `regress/results/runs/<dut>/<config>/<test>_s<seed>/`，内含 `sim.log`（仿真 stdout+stderr 合并）与 `result.yaml`（实测字段：`test/config/seed/status/compared/mismatches/uvm_errors/c_status`）；`--wave` 时另有波形文件（`flow/run.py:19,78-113`）。
  - 判定来源：`DV_RESULT_RE` 匹配 `DV_RESULT: TEST=… CONFIG=… SEED=… STATUS=PASS|FAIL`；日志里没有该行 → `kind=crash`、reason `no DV_RESULT line in sim.log`（`flow/run.py:13,98-102`）。
  - triage：`first_error()` 取日志第一条 `UVM_ERROR/UVM_FATAL`（含 `[id]`），没有则退而取崩溃行；`normalize()` 把地址/路径/裸数字换成占位符；`signature()` + `cluster()` 按签名聚类 bad job（`regress/triage.py:14-42`）。
  - 回归产物 `regress/results/<run_id>/`，`run_id = <dut>_<tier>_<YYYYMMDD>_<hash6>`；job 目录 `runs/<dut>/<config>/<name>/`；`report.md` 含"失败聚类 / 失败明细（log 路径 + 复现命令）/ 按 testpoint·config 汇总 / expected-fail / 全部 job（`--all`）"（`regress/runner.py:26-49,195-209`、`regress/report.py:14-84`）。
  - 复现开关：`dv regress --wave-on-fail`（失败 job 重跑带波形）、`--only-failed <run_id>`、`--retries`、`--all`；`dv run -t <case> --seed <s> --wave`。
  - 波形：Verilator 落 `trace.vcd`（本机缺 lz4 头，`--trace-fst` 不可用），VCS 落 `trace.fsdb`（**未验证**）；由 `dv build` 生成的 `dvstack_wave_dump` 模块 bind 到 top，只有传 `+DV_WAVE=<path>` 才 `$dumpfile`/`$dumpvars`（VCS 为 `$fsdbDumpfile`/`$fsdbDumpvars(0, top)`）（`flow/backends/verilator.py:73-90`、`vcs.py:38-50`）。
  - 打开波形：`dv wave [-t --dut --config --seed | --run-dir <dir> | --file <wave>]`；viewer 按 `toolchain.yaml` 的 `waveform`（verilator→surfer、vcs→verdi）顺序找，`open` 模板以波形所在目录为 cwd 启动（`flow/run.py:136-159`）。
  - formal 反例：sby 的 `engine_*/trace*.vcd` 收进 formal 报告，报告直接给 `dv wave --file <trace>` 提示（`formal/sby.py:98-107`、`formal/result.py:92-104`）。
  - RTL 源码位置：`dv sync` 拉取到 `.dv/designs/<name>/`（`flow/sync.py:127-135`），或 `dv.toml` 里 local design 的 `path`；合并 filelist `build/<dut>/<cfg>/files.f` 给出编译顺序与 incdir（`flow/filelist.py:103`）。
  - 波形工具实测（本机）：`surfer 0.7.0` 在 `/opt/homebrew/bin/surfer`，`--help` 明示只支持 **VCD / FST / GHW**；有 `server`（headless）与 `--command-file` / `--script` 批处理，底层是 `wellen 0.20.5`。**缺** `gtkwave` / `fst2vcd` / `verdi` / `fsdb2vcd` / `vcd2fsdb`；venv 内无 `vcdvcd` / `pyvcd` / `pywellen` / `numpy`。
  - 已有真实 VCD 可作探针验证素材：`examples/ref_subsystem/formal/results/refsub_formal_20261211_e49c47_r4/refsub/cfg_default/refsub_tp04_03_formal_01/engine_0/trace.vcd`（formal 反例 trace）。
  - 外部事实（已查证）：`pywellen` 在 PyPI，是 wellen 的 Python 绑定，读 VCD/FST/GHW。`fsdb2vcd` 是 Verdi 自带工具（需 Verdi 安装与 license），公开文档给出的开关：
    - 整文件：`fsdb2vcd TOP.fsdb -o TOP.vcd`
    - 指定模块：`fsdb2vcd TOP.fsdb -s /tb/dut/u_digital -level 0 -o digital.vcd`（`-level 0` = 该模块及子模块所有信号；`-level 1` = 不含子模块，但含内部信号）
    - 指定时间段：`fsdb2vcd TOP.fsdb -bt <t> -et <t> -o out.vcd`（时间可带单位 `s|ms|us|ns|ps|fs`，默认 ns）
    - 指定多个信号：`-s <sig1> <sig2> … -bt … -et … -o …`
    - FSDB 版本过新打不开时，用新版 Verdi 转 VCD、再用旧版 `vcd2fsdb` 转回 —— 版本兼容是真实存在的坑
  - **FSDB 可以直读，不必转换**（已查证）：Verdi 自带 **FsdbReader** 库，路径形如 `<verdi>/share/FsdbReader/linux64`，通过 `LD_LIBRARY_PATH` 加载、C API 调用。公开项目的用法是 `print_header`（列出全部信号与 idcode）→ `dump_signal`（单信号的 time/value 序列）→ `get_sim_endtime`，即"先列信号、再按信号取时间窗"的随机访问，与探针的访问模式一致，无中间文件。代价：依赖 Verdi 安装路径与版本、需 C 绑定或编译、license 条款待确认、**本机（macOS、无 Verdi）完全无法验证**。

## 3. 范围

### 3.1 skill 清单与内容来源

| skill | 触发场景 | `SKILL.md` 内容 | `references/` | 主要来源 |
|---|---|---|---|---|
| `dvstack-flow` | 跑 `dv`、看产物、工具/配置/编译期报错 | 前置（toolchain 校验、`dv sync` 先行）、11 个子命令各自职责、常用组合链、产物目录、退出码语义；**运行期 FAIL 一律转 `dvstack-debug`** | `commands.md`（逐命令开关与产物）、`troubleshooting.md`（命令跑不起来 / 编译不过 / 产物缺失 → 原因 → 处理） | `docs/*_guide.md` 的"五分钟跑通/命令面/常见报错"节、spec §9、各 `summary.json` 形状 |
| `dvstack-tb` | 写/改 tb、agent、driver、monitor、scoreboard、checker、coverage、case | hook-only 铁律、基类 hook 签名速查、Verilator 限制、四类 case 要点、示例指针 | `hooks.md`、`verilator.md`、`vip.md`、`ral.md`、`c-bridge.md`、`soc.md` | `hdl/uvm_lib/README.md`、spec §6/§16/§17/§18/§19、`docs/{vip,ral,c_case,soc,testcase}_guide.md`、`flow/lint.py` |
| `dvstack-testplan` | 写/改 testplan、testlist、case 命名与登记、review | ID 契约、字段语义、追溯链、lint 会拦什么、review 入口 | `id-contract.md`、`testlist.md`、`review.md` | spec §12、`docs/methodology.md` §4/§5/§6、`docs/testcase_guide.md`、`docs/review_checklist.md` |
| `dvstack-debug` | 仿真 FAIL / crash / timeout / mismatch，要定位根因 | 定位流程（分类 → 取第一条错误 → 复现 → 波形与 RTL 对齐 → 给结论和下一步）、只读边界、**用 `scripts/wave_probe.py` 解析波形**（FSDB 经 Verdi `fsdb2vcd` 按需转 VCD —— 服务器主场景；VCD 零依赖直解 —— 当前主验证对象；FST/GHW 需可选 pywellen） | `log.md`（`sim.log` / `result.yaml` / `DV_RESULT` / triage 聚类与复现命令）、`wave.md`（`--wave` / `--wave-on-fail` / `trace.vcd` 与 `trace.fsdb` / `dv wave` 给人用 / 格式支持矩阵 / 探针子命令与输出判读 / **服务器上用真 FSDB 复验的清单**）、`rtl.md`（从层次路径反查 `.dv/designs/` 或 local design、`files.f`、wrapper/bind）、`failure-modes.md`（crash / timeout / mismatch / `c_status` / 复位 / Verilator 特有挂死 → 判据 → 下一步）；`scripts/wave_probe.py`（只读探针，T13） | §2 的 debug 事实（`flow/run.py`、`regress/triage.py`、`regress/report.py`、`flow/backends/*`、`formal/sby.py`）、`docs/{c_case,soc,vip,ral}_guide.md` 排错节、`docs/design_onboarding.md` §6 |

### 3.2 目录形态

```
skills/
├── README.md                     # 用途、索引、两种安装方式、不随 wheel、与 docs 的关系、同步规则
├── dvstack-flow/
│   ├── SKILL.md
│   └── references/{commands.md,troubleshooting.md}
├── dvstack-tb/
│   ├── SKILL.md
│   └── references/{hooks.md,verilator.md,vip.md,ral.md,c-bridge.md,soc.md}
├── dvstack-testplan/
│   ├── SKILL.md
│   └── references/{id-contract.md,testlist.md,review.md}
└── dvstack-debug/
    ├── SKILL.md
    ├── references/{log.md,wave.md,rtl.md,failure-modes.md}
    └── scripts/wave_probe.py      # 波形探针：VCD 走 stdlib，FST/GHW 走可选 pywellen，FSDB 经 fsdb2vcd 按需转 VCD
```

体量约束：`SKILL.md` ≤ 150 行，单个 reference ≤ 150 行；不复制 docs 全文，只写可执行要点 + 来源指针。`wave_probe.py` 不计入行数上限，但不得改仓库源码与 run 产物、无第三方硬依赖（pywellen 为可选增强）。

### 3.3 安装方式（写进 `skills/README.md`）

- symlink：`ln -s <repo>/skills/dvstack-flow ~/.qoder/skills/dvstack-flow`（四个同理）
- copy：`cp -R <repo>/skills/dvstack-* ~/.qoder/skills/`
- 说明：skills 不随 wheel 分发；user repo 里 agent 通过 `dv --version` 与 `dv.toml` 判断自己在 DvStack 环境

## 4. 任务分解

| # | 任务 | 产出 |
|---|---|---|
| 1 | 建 `skills/README.md` + 目录骨架 | 索引、安装方式、"改 docs/CLI 必须同步 skills"规则、英文术语与中文 docs 的对照约定 |
| 2 | 写 `dvstack-flow` | `SKILL.md` + 2 个 references |
| 3 | 先写 `tests/test_skills.py` 骨架（frontmatter / 引用存在 / `dv` 子命令合法 / 无绝对路径 / 无密钥形态 / **无 CJK 字符**） | 校验先行，后续每写一个 skill 都能立刻跑 |
| 4 | 写 `dvstack-tb` | `SKILL.md` + 6 个 references（工作量最大，按 reference 逐个落） |
| 5 | 写只读探针 `skills/dvstack-debug/scripts/wave_probe.py` + `tests/test_wave_probe.py` | stdlib 流式 VCD 解析（`--list` / `--timescale` / `--at` / `--window` / `--edges`，选择器 `--scope` / `--signals` / `--level`）、事件数上限；**FSDB 分支**：找 `fsdb2vcd` → 下推 scope/信号/时间窗 → 临时 VCD → 同一解析器，找不到工具明确报错；pywellen 可选分支；单测用仓库内真实 VCD + fake converter |
| 6 | 写 `dvstack-debug` | `SKILL.md` + 4 个 references（`log.md` / `wave.md` / `rtl.md` / `failure-modes.md`）；`wave.md` 写格式支持矩阵与探针用法，所有命令实跑验证 |
| 7 | 写 `dvstack-testplan` | `SKILL.md` + 3 个 references |
| 8 | 文档同步 | `docs/framework_spec.md` §1/§2/§11、`.agent/CONTEXT.md`、`plan-verification-framework.md` story 表 + S13 段 |
| 9 | 走查验收 | 在 `examples/minimal` 与 `examples/soc_minimal` 按 skills 文本执行命令序列与 debug 定位流程，核对描述与实际一致；**不改示例代码** |

## 5. 验收

| # | 项 | 判定 |
|---|---|---|
| A1 | 4 个 skill 目录齐全 | 每个 `SKILL.md` frontmatter 合法，`name` == 目录名，`description` 非空 |
| A2 | 引用完整 | `SKILL.md` 引用的 references 都存在；references 里引用的 `docs/…`、`src/dvstack/…`、`examples/…` 路径都存在（测试可判定） |
| A3 | 命令不漂移 | 文本中出现的 `dv <sub>` 全部属于 `dv --help` 的 11 个子命令（测试可判定） |
| A4 | 环境中立 | 无绝对路径（如 `/Users/…`）、无密钥形态字符串（测试可判定） |
| A5 | 硬约束对齐 | T6 的约束清单与 `flow/lint.py` 检查项逐条对应，核对表落在 `skills/README.md` |
| A6 | flow 走查 | 按 `dvstack-flow` 在 `examples/soc_minimal` 跑 `dv lint` / `dv lint filelist` / `dv testplan check` / `dv regress`，退出码与产物路径与描述一致 |
| A7 | tb 走查 | `dvstack-tb` 的 hook 片段与 `examples/soc_minimal`、`examples/minimal` 现有代码逐条比对，无与实际冲突的规则 |
| A8 | 单测全绿 | `cd tests && ../.venv/bin/python -m unittest discover -p "test_*.py"`（含新增 `test_skills.py`） |
| A9 | 文档一致 | spec §1/§2/§11、`.agent/CONTEXT.md`、主计划 story 表都已反映 `skills/` 与 S13 |
| A10 | debug 走查 | 在 `examples/soc_minimal` 跑负向 case `socdemo_tp02_02_c_01`（确定 FAIL）：按 `dvstack-debug` 的步骤能从 `sim.log` 取到第一条 mismatch、从 `result.yaml` 读到 `mismatches=8`、用 `--wave` 生成 `trace.vcd` 并用 `wave_probe.py --window/--edges` 提取到冲突地址；给出的嫌疑位置指向实际存在的 RTL/tb 文件 |
| A11 | 全英文 | `skills/` 下所有 `.md` 不含 CJK 字符（测试可判定）；引用中文 docs 时给仓库相对路径 + 英文章节标题 |
| A12 | 探针实测 | `wave_probe.py` 在仓库内真实 VCD（`examples/ref_subsystem/formal/.../engine_0/trace.vcd`）与 soc_minimal 负向 case 生成的 `trace.vcd` 上实跑：`--list` 的 scope 树与信号数、`--timescale`、`--at` / `--window` / `--edges` 输出与人工核对一致；`tests/test_wave_probe.py` 全绿 |
| A13 | FSDB 转换 backend（fake converter） | 单测注入假 `fsdb2vcd`：验证 `-s` / `-level` / `-bt/-et` / `-o` 拼装正确、时间单位换算正确、转换产物被正确解析、临时文件默认清理且 `--keep-converted` 保留；**同一波形 + 同一选择器第二次查询命中缓存不重转**；`fsdb2vcd` 不在 `PATH` 时报错并给 `VERDI_HOME` / `PATH` 提示，不静默成功 |
| A14 | FST 路径 | `pywellen` 可装则用真实 FST 实测 `--list` / `--window`；不可装则标"未验证"，并实测"缺 pywellen 时 FST 明确提示、VCD 路径不受影响" |
| A15 | 服务器落地与真机复验（待部署） | `wave.md` 给出清单：`dv regress --wave-on-fail` 拿 `trace.fsdb` → 探针按 scope/时间窗解析 → 与 Verdi 人工读数核对；并落地 FsdbReader 直读 backend，与转换 backend 对同一波形同一查询的输出做一致性比对。本机不声称已验证，结果回填 §8 |

## 6. 风险与回退

| # | 风险 | 缓解 |
|---|---|---|
| R1 | docs/CLI 改了 skills 没改 | references 顶部标来源；`test_skills.py` 机械校验命令与路径；`skills/README.md` 写同步规则 |
| R2 | 触发过宽（普通工程也命中） | `description` 明确限定"存在 `dv.toml` 的 DvStack user repo"；三个 skill 边界互不重叠 |
| R3 | 描述与实际行为不符（最危险） | 每条规则标来源 + A6/A7 走查；VCS 等未验证后端显式标注"未验证"，不写成可用 |
| R4 | 体量膨胀 | §3.2 行数上限；只写可执行要点 + 指针 |
| R5 | 被当成可执行脚本误用 | skills 不含脚本、不含删除/写操作指令，只允许只读检查与 `dv` 命令 |
| R6 | agent 打不开 GUI 波形，skill 写成"用 surfer 看"等于不可执行 | T13：`dv wave` 明确标为给人用；agent 路径是 VCD 文本只读解析，片段在 A10 实跑验证 |
| R7 | debug 顺手改代码，根因未确认就动 RTL/tb | T14：debug 只输出定位结论与建议；改代码转 `dvstack-tb`，RTL 改动另走 plan 审批 |
| R8 | 英文正文与中文 docs 术语对不上 | `skills/README.md` 给术语对照（objection / drain time / mismatch / testpoint 等）；references 引用 docs 时附中文原标题 |
| R9 | 全层次 `$dumpvars` 的 VCD 可能很大，整文件进内存会爆 | 探针流式解析 + `--max-events` 上限；用法是先 `--list` 找信号，再按时间窗/单信号取，不整文件 dump |
| R10 | `pywellen` 是外部可选依赖，本机未装、FST/GHW 无产物 | 不写进 `pyproject.toml`；缺失时降级到 VCD-only 并明确提示；FST/GHW 标"未验证"；实施时若要安装先征得同意 |
| R11 | FSDB 整文件转换体积/耗时失控 | 默认按需转换：给 `--scope` / `--signals` 或时间窗才转；缺选择器时先提示而不是整文件转；转换失败或超时给明确报错 |
| R12 | FSDB 版本过新，旧 Verdi 读不了 | 报错时提示换 Verdi 版本（新版转 VCD、旧版 `vcd2fsdb` 转回是公开做法）；不假装解析成功 |
| R13 | 中间 VCD 写盘越界 | 只写临时目录，默认清理；绝不写 run 目录或仓库源码；`--keep-converted` 显式保留 |
| R14 | FsdbReader 直读依赖 Verdi 版本/路径与 license 条款 | 直读 backend 留到服务器上做；探测库路径失败即回退转换 backend 并说明原因；license 条款在实施前确认 |
| 回退 | — | `skills/`、`tests/test_skills.py`、`tests/test_wave_probe.py` 均为加性改动，删除即回退；不动 `src/dvstack` |

## 7. 实施顺序

1. 任务 1（README + 骨架）
2. 任务 2（`dvstack-flow`，命令面最确定，先落地）
3. 任务 3（测试骨架，先有校验）
4. 任务 4（`dvstack-tb`，按 reference 逐个）
5. 任务 5（`wave_probe.py` + 单测：真实 VCD 实跑 + FSDB fake converter）
6. 任务 6（`dvstack-debug` 的 `SKILL.md` 与 4 个 references）
7. 任务 7（`dvstack-testplan`）
8. 任务 8（文档同步）
9. 任务 9（走查 + 全量单测）

## 8. as-built（2026-12-14 实施）

### 8.1 落地清单

| 路径 | 内容 |
|---|---|
| `skills/README.md` | 索引、两种安装方式、**硬约束与执法者对照表**（哪些由 `dv lint` / `dv testplan check` 强制、哪些只是约定）、英中术语对照、同步规则 |
| `skills/dvstack-flow/` | `SKILL.md` + `references/{commands.md,troubleshooting.md}` |
| `skills/dvstack-tb/` | `SKILL.md` + `references/{hooks.md,verilator.md,vip.md,ral.md,c-bridge.md,soc.md}` |
| `skills/dvstack-testplan/` | `SKILL.md` + `references/{id-contract.md,testlist.md,review.md}` |
| `skills/dvstack-debug/` | `SKILL.md` + `references/{log.md,wave.md,rtl.md,failure-modes.md}` + `scripts/wave_probe.py` |
| `tests/test_skills.py` | 8 项机械校验 |
| `tests/test_wave_probe.py` | 17 项（fixture + 仓库内真实 formal trace + fake converter） |
| 文档同步 | `docs/framework_spec.md` §1/§2/§11、`.agent/CONTEXT.md`、`plan-verification-framework.md`（story 表 + S13 段 + 里程碑 + 拓扑序 + JSON 附录） |

共 4 个 `SKILL.md` + 15 个 reference + 1 个 README + 1 个探针脚本；所有 `.md` 均 ≤ 150 行。
未改 `src/dvstack/` 任何文件，未改任何示例代码。

### 8.2 与计划的偏差

| # | 偏差 | 原因 |
|---|---|---|
| D1 | **FST/GHW 直读未实现**，探针明确报"需要可选 pywellen" | PyPI 与 GitHub 都取不到 pywellen 的真实 API（JS 挑战 / fetch 失败），不凭空写接口；本机也没有 FST 产物（Verilator 缺 lz4）。A14 的"可装则实测"分支未执行，需先征得同意安装 |
| D2 | 缓存改为显式 `--cache`，默认转换后即删 | 计划同时要求"默认清理"与"重复查询不重转"，两者只有在缓存可选时才不冲突；`--keep-converted` 保留单次转换 |
| D3 | 选择器支持**去位宽后缀**匹配（`addr` 命中 `addr[9:0]`） | 走查实测：VCD 向量名带位宽后缀，按裸名选不中；已补单测 |
| D4 | `--window` 可与 `--list` / `--timescale` / `--edges` 组合 | FSDB 需要时间窗作为**转换选择器**，而 `--list` 是查询模式；计划未细化模式互斥，实测后放宽（仍禁止与 `--at` 组合） |
| D5 | 全英文校验豁免行内代码与围栏代码 | 工具的真实报错是中文，必须原样引用才能匹配；正文仍强制无 CJK |
| D6 | 两条实测坑写进 skill，但**未改 framework** | ① `dv run --wave` 间歇性启动即 SIGABRT（rc=-6、`sim.log` 只有栈告警、`trace.vcd` 0 字节、`result.yaml` 不重写）；② Verilator VCD 头写 `$timescale 1ps`，但时间戳数值与 UVM 日志的 ns 时刻同尺度 |
| D7 | **一度误判 ① 为栈不足并改了 `flow/run.py`，取证后完全撤销** | 抬限实验本身有缺陷：`ulimit -s 65532` 超过硬上限 65520 而失败，实际仍跑在 8 MB；且 macOS 禁止进程自抬 `RLIMIT_STACK` 软上限（`setrlimit` 返回 EINVAL），改动是空操作。对照实验：带波形 **6/20** 崩、不带 **0/6**、64 MB 下仍 **3/6** 崩；6 份崩溃报告签名一致（`SIGABRT ← abort ← malloc_zone_error ← free_list_checksum_botch`，落在 `uvm_coreservice_t::get`）→ 上游 Verilator 5.050 **堆破坏**，与 `dvstack_exit.sv` 兜的退出期同族但发生在启动期。`git diff` 确认 `src/dvstack/flow/run.py` 与 `tests/test_flow_run.py` 零改动 |

### 8.3 验收实测

| # | 结果 |
|---|---|
| A1 | ✅ 4 个 skill 目录齐全，frontmatter 合法、`name` == 目录名、`description` 非空 |
| A2 | ✅ 引用与仓库路径全部存在（跨 skill 引用改用 `skills/<name>/references/...` 形式） |
| A3 | ✅ 文本中的 `dv <sub>` 全在 11 个子命令内 |
| A4 | ✅ 无机器相关绝对路径、无密钥形态字符串 |
| A5 | ✅ 对照表落在 `skills/README.md`，逐条标出 `lint.py` / `testplan.py` 的执法点，并明确 env/agent 继承与 SV 内 covergroup 命名只是约定 |
| A6 | ✅ `examples/soc_minimal`：`dv lint` OK、`dv lint filelist` OK、`dv testplan check` OK、`dv regress` **3/3 ok**（run `socdemo_smoke_20261214_384165`） |
| A7 | ✅ hook 片段与示例代码逐条比对；coverage 片段按 `refsub_apb_coverage` 的真实 `with function sample(...)` 形态改写（初稿凭空写的 `item` 字段已删） |
| A8 | ✅ 全量单测 **Ran 303 tests … OK**（278 + 8 + 17） |
| A9 | ✅ spec §1/§2/§11、CONTEXT、主计划（含 JSON 附录，解析通过、15 个 story）均已同步 |
| A10 | ✅ 负向 case `socdemo_tp02_02_c_01`：FAIL 退出码 1、`compared=84 mismatches=8 uvm_errors=8 c_status=1`；第一条 `UVM_ERROR @ 1095` 指认 `addr=0x040 wdata=0xe0000000`；探针 `--window 1080 1096` 在 **t=1085** 取到 `we=1 addr=0001000000 wdata=1110…0000`，`--at 1090` 确认 `valid=1 ready=1`，与 checker 报错时刻一致 |
| A11 | ✅ `skills/` 下所有 `.md` 正文无 CJK（工具原文在代码 span 内） |
| A12 | ✅ 探针在仓库内真实 formal trace（381 信号 / 7 scope）与 soc_minimal 负向 case 的 `trace.vcd`（259 信号 / 27 scope）上实跑，`--list/--timescale/--at/--window/--edges/--json` 输出与人工核对一致 |
| A13 | ✅ fake converter 单测覆盖 `-s/-level/-bt/-et/-o` 拼装、时间单位、转换后解析、默认清理、`--keep-converted`、`--cache` 只转一次、转换失败与缺工具的报错 |
| A14 | ⚠️ 部分：pywellen 未安装 → FST/GHW 的明确缺依赖提示已实测；真实 FST 实测未做（D1） |
| A15 | ⏳ 待服务器：清单已写进 `references/wave.md`（`--wave-on-fail` → `trace.fsdb` → 探针 → 与 Verdi 人工读数核对 → 回填） |
| A16 | ✅ `--wave` SIGABRT 已取证归因（D7）：对照实验 20 次带波形 6 崩 / 6 次不带 0 崩 / 64 MB 栈下 6 次 3 崩；6 份 macOS 崩溃报告签名一致；framework 改动已撤销，`git diff` 为空；撤销后全量单测复跑 **Ran 303 … OK**。Linux 侧未实测，`references/wave.md` 已把预期表现（glibc abort / SIGSEGV、shell 可自抬栈软上限）标为未验证 |

### 8.4 未做项

- FST/GHW 的 pywellen 直读（需同意安装可选依赖后实现并实测）。
- FsdbReader 直读 backend（服务器上落地，接口已按可插拔设计；转换 backend 保留为回退）。
- `dv skills install` 子命令（本 story 明确不做）。
- `--wave` 间歇 SIGABRT 的根治（D7：上游 Verilator 5.050 堆破坏）。可选路径是升级 Verilator 或缩小 dump 层次，属工具/flow 决策，需另立计划；S13 只在 skill 里给出判据与处置。
