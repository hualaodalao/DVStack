# Spike：Verilator 5.050 + verilator/uvm（go/no-go）

> 日期：2026-12-02 ｜ 结论：**GO（带两条降级：`UVM_NO_DPI`、无 `final`/无功能覆盖率）**

## 环境

| 项 | 值 |
|---|---|
| Verilator | 5.050 2026-07-01（homebrew，arm64） |
| UVM | `github.com/verilator/uvm` master 快照（2026-12-02），本地 `.tools/verilator-uvm/`（gitignore，不随仓库分发） |
| 获取方式 | `git clone` 在本机代理下 TLS 失败；改用 `curl https://codeload.github.com/verilator/uvm/tar.gz/refs/heads/master` 成功 |
| C++ | Apple clang，`-std=gnu++20`（Verilator 默认） |

## 结果

| # | 能力 | 验证方式 | 结果 |
|---|---|---|---|
| 1 | 基本运行 | hello test，`+define+UVM_NO_DPI` | **PASS**：UVM_ERROR 0；elab+cvt 2.5s，总 walltime 37s（361 modules / 1971 C++ 文件） |
| 2 | factory create + `set_type_override` | `base_drv` → `drv_override`，report_phase `$cast` 校验 | **PASS**（hook `drive_item()` 走覆盖后实现） |
| 3 | config_db 精确名 get/set | `uvm_config_db #(int)::set(null,"*","active",1)` / `get(this,"","active")` | **PASS** |
| 4 | sequence → virtual sequencer → driver | `seq.start(env.vs)`，4 个 item 经 `get_next_item/item_done` | **PASS** |
| 5 | analysis port → `uvm_analysis_imp` / `uvm_subscriber` | driver.ap → scoreboard.imp + cov.analysis_export | **PASS**（count=4） |
| 6 | constrained random + inline `with` | `t.randomize() with { t.data < 8; }` | **PASS** |
| 7 | `final` 方法（hook 封闭） | `final task run_phase` | **FAIL：语法错误**（Verilator 不支持 `final` 方法） |
| 8 | covergroup 采样（`--coverage`） | `cg.sample()`，查 coverage.dat | **不采集**：只生成空壳（`get_coverage` 恒 0），coverage.dat 无 user 条目；line coverage 正常写出 |
| 9 | DPI 完整路径 | 不加 `UVM_NO_DPI` | **链接失败**：fork 的 DPI C 源未链入；手工编 `src/dpi/*` 又因 Linux/工具链宏（`malloc.h`、vendor backend、`M_UVM_*`）编译失败，仓库不带 DPI 构建配方 |
| 10 | config_db 通配 / 层级查找（`UVM_NO_DPI` 下走 `UVM_REGEX_NO_DPI` 纯 SV 回退） | `set(null,"uvm_test_top.*",y=2)`、`set(null,"uvm_test_top.mid.*",z=3)`，leaf 里 `get(this,"",..)` | **PASS**：y=2 z=3 均命中；父 scope 精确 set（x）不被子组件继承，为 UVM 标准语义 |

> 环境坑：在 `/tmp` 下直接运行刚编出的 Verilator 二进制会卡在 macOS dyld（exit 137、无输出），曾因此误判为"config_db 查找挂起"。复核须在项目目录（如 `build/`）下运行。

## 决定（对 S3 的约束）

1. **Verilator 冒烟路径固定 `+define+UVM_NO_DPI`**；骨架只用 UVM 1.2 标准特性，不用 `uvm_hdl_*` backdoor。`UVM_NO_DPI` 下 config_db 通配/层级查找可用（纯 SV 回退），但骨架仍约定：cfg/vif 用显式句柄传递、config_db 只做 top→test 的 vif 分发——理由是 fail-loud（漏传立即 fatal，而 config_db 漏配会静默得到默认值），不是仿真器限制。
2. **hook 封闭不用 `final`**（VCS 支持但本机验证不了，且 examples 必须能在 Verilator 跑）。改为 fail-loud：基类 phase 流程若被覆盖且未调 super，env 未创建 → 基类 run_phase 立即 `UVM_FATAL`；结构检查由 `dv lint`（S6）兜底。T3 据此修订。
3. **Verilator 不出功能覆盖率**，与主计划 D3 一致：覆盖率签核只在 VCS/Verdi（S8）；本机冒烟只验 PASS/FAIL + `DV_RESULT` 行。`dvstack_coverage_base` 仍按 UVM 标准写 covergroup，在 VCS 上生效。
4. DPI 路径（S5 DPI-C golden）只在 VCS 验证。
5. 结果行 `DV_RESULT:` 与 `+DV_RESULT_FILE` 用 `$display`/`$fwrite` 写，不依赖 DPI。

## 编译时间基线

全量约 38s（`-j 4`）；example 用 `--Mdir` 复用产物，S6 flow 对 uvm_lib 做预编译缓存。
