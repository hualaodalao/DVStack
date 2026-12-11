# 复用指南：把 DvStack 接到新 DUT

参考实现：`examples/ref_subsystem/`（APB3 配置通道 + AXI4 数据通道，含并发、C 辅助 case、formal、coverage、gate 全流程）。
规范出处：`docs/framework_spec.md`；design 接入细节见 `docs/design_onboarding.md`。

---

## 1. 换 DUT 要改的文件

`dv init <dir> --dut <dut>` 之后按下表改；框架本身（`dv` CLI、`uvm_lib`、模板）不动。

| 文件 | 必改 | 说明 |
|---|---|---|
| `dv.toml` | 是 | `duts`、`[[design]]`（`url`/`ref` 或本地 `path`）、可选 `[components] load` |
| `design/filelists/<repo>.dv.f` | 是 | design 仓库交付；`dv lint filelist` 三条规则（无绝对路径/`..`、无跨仓库 `-f`、无 `-pvalue`） |
| `tb/<dut>/top/<dut>_if.sv` | 是 | 每个通道一个 if；refsub 有 `refsub_apb_if` / `refsub_axi_if` |
| `tb/<dut>/wrappers/<dut>_wrap.sv` | 是 | 只做端口映射，不写 `always`/class/plusarg |
| `tb/<dut>/top/<dut>_top.sv` | 是 | 例化 wrapper、参数链（`-G`）、config_db 下发 vif 与参数真值 |
| `tb/<dut>/top/<dut>_sva_bind.sv` | 否 | bind 断言；Verilator 编译固定带 `--assert`，触发即终止仿真 |
| `tb/<dut>/env/<dut>_pkg.sv` | 是 | cfg / item / driver / monitor / agent / scoreboard / coverage / env / 序列 |
| `tb/<dut>/configs/*.yaml` | 是 | `params` / `defines` / `plusargs` / `clk_ns` / `rst_ns` |
| `tb/<dut>/<dut>_tb.f` | 是 | 编译顺序：if → wrapper → pkg → top（bind 文件在末尾） |
| `testplan/<dut>_testplan.yaml` | 是 | testpoint 与 case 的唯一真源；孤儿 case 会被 `dv testplan check` 报错 |
| `tests/<dut>/{directed,random,c,formal}/` | 是 | 一个 case 一个文件，类名 = 文件名，命名 `<dut>_tp<nn>_<mm>_<kind>_<idx>` |
| `regress/testlists/<dut>_smoke.yaml` | 是 | 回归入口；负向 case 不进 testlist（用 `dv run` 单独看退出码） |
| `coverage/<dut>.yaml` | 否 | 缺省 `scope: [design]`、阈值不判定（functional 仍按 100） |
| `signoff/<dut>.yaml` | 否 | 缺省 `tier: nightly`、四项门禁全开、零 waiver |
| `c_cases/<dut>/**` | 否 | 用 C 辅助 case 才要（`docs/c_case_guide.md`） |
| `formal/<dut>.yaml` | 否 | 用 formal 才要（`docs/formal_guide.md`） |

一次走完：

```
dv sync → dv lint filelist → dv lint → dv testplan check → dv build
→ dv run -t <case> → dv regress -l regress/testlists/<dut>_smoke.yaml --cov
→ dv coverage → dv formal --config <cfg> → dv gate
```

## 2. 双通道怎么搭

每个通道一套 if → driver → monitor → agent → scoreboard → coverage；差别只在"多一个 if、多一个 agent、多一次 config_db 下发、多一次 analysis port 连接"。refsub 的四个落点：

1. **top**：`refsub_top` 例化 `refsub_apb_if` / `refsub_axi_if`，各下发一次 vif（config_db 精确 scope `uvm_test_top`），参数真值（`fifo_depth` / `max_len` / `id_width` / `max_out`）也走 config_db，env 的影子模型按同一组值建模。
2. **test**：`build_env()` 里 get 两个 vif，直接赋给 env 成员（`denv.apb_vif` / `denv.axi_vif`），再 `env = denv`。
3. **env**：`create_components()` 里各 create 一个 agent / scoreboard / coverage；`connect_extra()` 里 `apb_agt.mon.ap` 与 `axi_agt.mon.ap` 分别接自己的 scoreboard 与 coverage。
4. **序列**：item 序列起在各自 agent 的 sequencer 上，虚拟序列（`refsub_vseq`）在 `env.vseqr` 上按登记顺序串行编排两种 step。

两个通道共享的状态（refsub 是配置寄存器 + FIFO）只建一份 `refsub_model`，两个 scoreboard 都持有它；**按事务观测顺序推进模型**，所以并发场景只能发"安全流量"，精确期望（满 / 空 / 错误 / flush）留给串行定向 case。

C 侧要访问某条通道时，桥（`refsub_c_bridge extends dvstack_c_bridge_base`）与该通道的 driver 同构：期望事务写进同一个 scoreboard 的 `exp_imp`，再自己驱动两相时序。

## 3. 并发总线（outstanding / 多 ID / 乱序）怎么做

refsub 的 AXI4 从口允许多个事务同时在途、跨 ID 乱序完成。四个组件的分工：

- **driver 入队即返回**：`drive_item()` 只把事务投进 mailbox 就 `item_done`，base 的 `get_next_item → drive_item → item_done` 因此不会卡在响应上。三个通道线程（AW / W / AR）各自 `forever`，AW 线程握手后把事务投进 `w_q`，所以 W beat 的归属顺序 = AW 接受顺序。队列里还有事务时下一拍接着发（`try_get`），否则撤 valid。
- **完成通知走 scoreboard**：scoreboard 比对完一笔事务后投 `cfg.done_mbx`，序列据此等——串行 case 逐笔等（事务之间严格不重叠），并发 case 一次发完再等全部。
- **monitor 逐拍采样 + 重组**：一个采样线程每拍处理五个通道；写侧用全局 AW 顺序队列 `wr_q[$]`（W beat 归队首、B 弹出队首），读侧用 per-ID 队列 `rd_q[NID][$]`（R beat 按 `rid` 归队首、`rlast` 收齐弹出）。`observe()` 从 `done_q` 取完整事务交给 `ap`。
- **scoreboard 按 ID 配对**：期望按 AW / AR 接受顺序入队，实际按完成顺序到达；写侧按 AW 顺序配对（B 顺序 = AW 顺序），读侧按 `rid` 配对（同 ID 保序），跨 ID 乱序不会配错。数据期望用**单一 expected FIFO** 按 R beat 到达顺序消费——因为出队顺序 = 服务顺序，与 AR 顺序可以不同。

覆盖点 `cp_outstanding` / `cp_ooo` 由 monitor 在事务完成瞬间采样（完成时仍在途的事务数、是否还有更早接受却未完成的跨 ID 读事务），所以并发 case 的覆盖是实测出来的，不是靠约束凑出来的。

**并发 case 的安全流量**（`refsub_conc_vseq`）：分阶段"写满 → 并发读空 → 补写 → 并发读回"；并发阶段只用合法参数、写入量 ≤ `DEPTH`、读 beat 总量 ≤ 已完成写入量、不在 flush 期间发事务。满 / 空 / 错误 / flush 的精确期望只在串行定向 case 里做。

## 4. 自写 agent 换成 VIP 的替换点

框架自带 `vip.apb`（APB3 master）与 `vip.axi`（AXI4 master 发激励 + slave 内存模型），加载与字段见 `docs/vip_guide.md`；参考实现 `examples/vip_minimal/`。替换边界在 agent 内部，env 往上不动：

- **要换的**：`tb/<dut>/env/<dut>_pkg.sv` 里的 `<dut>_<ch>_agent`（driver / monitor / sequencer）、对应的 item 与 item 序列；`dv.toml` 的 `[components] load`（`dv sync` 登记进 `dv.lock`）。
- **要改的**：`create_components()` 里那几行 `create` 与 vif 赋值（换成 VIP 的 interface 与 agent）；`connect_extra()` 里的 analysis port 连接（`vip.ap → dvstack_vip_adapter.analysis_export → sb.act_imp`，连接只能放这里，因为 `drv`/`rsp` 在 agent 自己的 `build_phase` 才创建）；VIP item → scoreboard item 的字段映射（adapter 的 `convert()`）。
- **不动的**：scoreboard / coverage / env 结构 / test 的 `build_env()` / testplan / 虚拟序列的编排（只换 sequence 类型；期望仍由序列写 `sb.exp_imp`）。

前提是组件 filelist 能进 `files.f`：`dv sync` 登记组件、`dv lint filelist` 通过（组件 filelist 与 design filelist 同一套规则：禁绝对路径与 `..`、路径必须存在、只允许 `+define+`/`-define`/`+incdir+`/`-v`/`-y`，基准是 filelist 所在目录）；`dv build` 对未知 filelist 选项直接报错。`dv lint` 放行已加载组件目录下的 `*_pkg.sv`，未加载的包名仍然 WARN。

注意 VIP 的响应约定与自写 agent 不同：APB driver 把 `rdata`/`slverr` 写回 item；AXI master driver 请求发出后立即 `item_done()`、响应异步填回并置 `completed`，序列用 `wait_done()` 等；AXI slave 是内存模型，越界与 `WRAP` 回 `SLVERR`。

---

## 5. SoC 层：软件驱动 + 被动观测

激励全部来自软件（C 测试经桥走 MMIO）、每条通路只做被动观测时，参考 `examples/soc_minimal/`（dut `socdemo`），手册 `docs/soc_guide.md`。与 subsystem 相比换掉的部分：

| 项 | subsystem | SoC |
|---|---|---|
| 激励 | UVM 序列写 `sb.exp_imp` | 自检查 C 测试（`c_cases/<dut>/selftest/<case>/`） |
| agent | active | 全部 passive（`cfg.is_active = 0`；`apb_agent.active = 0`） |
| 检查 | `dvstack_scoreboard_base`（in-order 期望队列） | `dvstack_checker_base`（act-only，期望由观测推演） |
| 观测事务 | 每通道一种 | 统一成一种（`kind` 字段），进同一个 `act_imp` |
| 驱动复用 | `c_cases/<dut>/golden` | `c_cases/_shared/`（跨 dut，lint C7 禁止在此定义入口） |
| 收尾 | `report_phase` 里的残留期望 | case 调检查器的 `final_check()`（tb 侧不得覆盖 `report_phase`） |

观测 agent 必须继承 `dvstack_agent_base #(T,T)` 并在 env 的 `create_components()` 里创建；观测点走 DUT 顶层输出端口，不用 bind / 层次引用。

---

## 6. 参考文件索引（`examples/ref_subsystem/`）

| 主题 | 文件 |
|---|---|
| 语义真源（SV scoreboard 与 C golden 共用） | `design/README.md` |
| 双通道 env / 并发 driver / per-ID 重组 / 并发 scoreboard | `tb/refsub/env/refsub_pkg.sv` |
| 顶层参数链与 vif 分发 | `tb/refsub/top/refsub_top.sv`、`tb/refsub/wrappers/refsub_wrap.sv` |
| 并发流量编排 | `tests/refsub/random/refsub_tp02_03_rand_01.sv`（`refsub_conc_vseq`） |
| C 辅助 case | `c_cases/refsub/**`、`tests/refsub/c/refsub_tp03_01_c_01.sv` |
| formal 性质 | `tests/refsub/formal/*.sv`、`formal/refsub.yaml` |
| 覆盖率与签核 | `coverage/refsub.yaml`、`signoff/refsub.yaml` |
