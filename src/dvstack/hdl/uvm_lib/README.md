# hdl/uvm_lib — 强约束 UVM 骨架

规定 tb 开发流程：phase、reset、objection、report、结果行全部由基类固化，用户只实现 hook。
最小可运行样例见 `examples/minimal/`。

## 复用 vs 自己写

| 基类 | 基类固化（不要碰） | 用户实现的 hook |
|---|---|---|
| `dvstack_cfg_base` | 读 `+DV_TEST/+DV_CFG/+DV_SEED`；`is_active`/`drain_time_ns`/`wait_rst` | 字段 + `apply_cfg()`（从 `+DV_PA_<KEY>` 读 tb config） |
| `dvstack_base_test` | build/run/report 流程、等复位、reseed、`DV_RESULT` 行与 yaml、FAIL 时 `$fatal(1)` | `create_cfg()` `set_config()` `build_env()` `run_test_sequence(phase)` |
| `dvstack_base_env` | 建 `vseqr`、持有 `cfg` | `create_components()` `connect_extra()` |
| `dvstack_base_sequence` | `pre_start()` 取 `env`/`cfg` | `body()` |
| `dvstack_agent_base #(REQ,RSP)` | active/passive 决定建不建 sequencer/driver；连 `seq_item_port` | `create_monitor()` `create_sequencer()` `create_driver()` |
| `dvstack_driver_base #(REQ,RSP)` | `get_next_item` → `item_done` 循环 | `drive_item(REQ)` `build_extra()` |
| `dvstack_monitor_base #(T)` | `ap`（analysis port）写出 | `observe(output T)`（无事务时置 `null`）`build_extra()` |
| `dvstack_scoreboard_base #(T)` | `exp_imp`/`act_imp`、期望队列、in-order 比对、mismatch 计数 | `compare(exp, act)` `item_str(T)` |
| `dvstack_checker_base #(T)` | act-only（无期望队列）：`act_imp` → `check()`、mismatch 计数、`report_phase` 打 `checker: checked=<n> failed=<m>` | `check(T)` `item_str(T)` |
| `dvstack_coverage_base #(T)` | `uvm_subscriber` 接口 | `sample(T)` |
| `dvstack_vip_adapter #(VIP_TXN, DV_TXN)` | 三方 tx → `ap` | `convert(VIP_TXN)` |
| `dvstack_ral_base` | build：建模型/adapter、`lock_model`、`reset`；connect：`set_sequencer`、`set_auto_predict(1)`、backdoor 分支；工具 `set_map_endianness(blk, endian, byte_addressing=1)` | `create_model()` `create_adapter()` `get_sequencer()` `get_hdl_path_root()` `apply_mapping()` |
| `dvstack_reg_adapter_base #(BUS_TXN)` | `provides_responses=0`、`reg2bus`/`bus2reg` 与类型检查 | `create_txn(rw)` `fill_op(txn, rw)` |

## hook 签名

```systemverilog
// test
virtual function dvstack_cfg_base create_cfg();            // 默认 dvstack_cfg_base；返回 <dut>_cfg
virtual function void set_config();                        // cfg.load() 之后、build_env() 之前
virtual function void build_env();                         // 必须 create env 并赋给 env 字段
virtual task run_test_sequence(uvm_phase phase);           // 复位释放后调用；序列经 env.vseqr 启动
// env
virtual function void create_components();
virtual function void connect_extra();
// sequence
virtual task body();                                        // env / cfg 字段已在 pre_start 填好
// agent
virtual function dvstack_monitor_base #(REQ) create_monitor();
virtual function dvstack_sequencer #(REQ, RSP) create_sequencer();
virtual function dvstack_driver_base #(REQ, RSP) create_driver();
// driver / monitor
virtual task drive_item(REQ item);
virtual task observe(output T t);
virtual function void build_extra();                         // build 期初始化（建 analysis port、$cast cfg），不覆盖 phase
// scoreboard / checker / coverage / vip
virtual function bit compare(T expected, T actual);
virtual function bit check(T t);                             // checker：返回 0 记 mismatch
virtual function string item_str(T t);
virtual function void sample(T t);
virtual function DV_TXN convert(VIP_TXN v);                 // 返回 null 表示丢弃
```

## 固化流程

```
build_phase          cfg = create_cfg(); cfg.load(); set_config(); build_env(); env.cfg = cfg
start_of_simulation   按 cfg.seed 重播种所有组件
run_phase            raise objection → 等 clk_rst_vif.rst_n（cfg.wait_rst）→ run_test_sequence() → drain → drop
report_phase         STATUS = (UVM_ERROR+FATAL == 0 && dvstack_metrics::mismatches == 0) ? PASS : FAIL
                     打印 "DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<s> STATUS=<PASS|FAIL>"
                     +DV_RESULT_FILE 指定路径时写 yaml（test/config/seed/status/compared/mismatches/uvm_errors）
                     写 dvstack_metrics::exit_status（0/1）；FAIL 则 $fatal(1)，退出码非 0
                     Verilator 下 dv build 生成的 dvstack_exit.sv 在 final 块按 exit_status 直接退出
```

## plusarg 约定（用户 tb 不写字面量）

| plusarg | 来源 | 谁读 |
|---|---|---|
| `+UVM_TESTNAME` `+UVM_SEED` | dv run | uvm_root / cfg.load |
| `+DV_TEST` `+DV_CFG` `+DV_SEED` | dv run | `dvstack_cfg_base::load()` |
| `+DV_CLK_NS` `+DV_RST_NS` | dv run | `dvstack_clk_rst_if`（默认 10 / 100） |
| `+DV_RESULT_FILE` | dv run | `dvstack_base_test::report_phase` |
| `+DV_PA_<KEY>` | tb config yaml 的 `plusargs:` | 用户 `apply_cfg()` 经 `dvstack_plusargs::get_cfg_int/str("KEY", v)` |

## 硬约束（`dv lint` 检查，ERROR 阻断 `dv build`）

1. test / env / sequence / agent / scoreboard / coverage 必须继承对应 `dvstack_*` 基类；`tests/<dut>/{directed,random,c}/` 每个文件恰好一个类、类名 = 文件名、直接或经另一个 test 继承 `dvstack_base_test`。
2. 不覆盖 phase 方法（`build_phase`/`run_phase`/...），只实现 hook；不直接调 `uvm_root`、`run_test()`（只在 `tb/<dut>/top/<dut>_top.sv`）、`$finish`、`$fatal`。
3. tb 里不写 plusarg / 宏字面量（`$value$plusargs` / `$test$plusargs`），参数经 cfg 对象。
4. 序列经 `env.vseqr` 启动；agent 的 active/passive 由 `cfg.is_active` 决定。
5. covergroup 命名 `cg_<dut>_tp<nn>_<mm>`；功能覆盖率只在 VCS 采集（Verilator 不采集）。
6. cfg / vif 用显式句柄传递（`env.cfg = cfg`、`agt.vif = vif`）；config_db 只用于 top → test 的 vif 分发，scope 固定 `"uvm_test_top"`、key 精确名、不用通配。

## 本机 Verilator 限制（代码里必须遵守）

- 固定 `+define+UVM_NO_DPI`：不用 `uvm_hdl_*` backdoor、DPI-C 路径只在 VCS 验证。
- virtual interface 不能与 `null` 比较（C++ 歧义）；用 `uvm_config_db::get` 的返回值或直接信任显式赋值。
- `` `uvm_analysis_imp_decl `` 必须放在 package scope，不能放在 class 内。
- 注释不能以 `Verilator` 开头（会被当作 metacomment）。
- 先声明、后使用的参数化类需要 `typedef class` 前置声明。
- `%f` 不用：时间类 plusarg 按 `%s` 读再 `.atoreal()`。

## 接入三方 VIP

- 框架自带两个 VIP：`vip.apb`（APB3 master）与 `vip.axi`（AXI4 master 发激励 + slave 内存模型），在 `hdl/vip/{apb,axi}/`，只依赖 `uvm_pkg`。`components.yaml` 登记 `kind: vip` + package 内 `filelist`，用户 `dv.toml [components].load` 加载，`dv sync` 登记进 `dv.lock`（不拉取、不记 sha256），`dv build` 在 uvm_lib 之后、design 之前生成 `# component <filelist 名>` 段。字段与限制见 `docs/vip_guide.md`。
- 自带之外的 VIP 放任意路径，同样按 `kind: vip`（随包）或 `kind: lib`（`dv sync` 拉取并校验 sha256）登记。
- env 的 `create_components()` 直接例化 VIP agent，其 vif/cfg 用显式句柄赋值；active/passive 由 agent 自己的 `active` 字段决定（`0` 时只建 monitor，AXI agent 则不建任何子组件）。
- 三方 tx 类型与 scoreboard 的 `T` 不同时，用 `dvstack_vip_adapter #(VIP_TXN, DV_TXN)`：实现 `convert()`，把 `vip.ap` 接到 `adapter.analysis_export`，`adapter.ap` 接到 `sb.act_imp`；**连接写在 `connect_extra()`**（driver/responder 在 agent 自己的 `build_phase` 才创建）。

## 接入寄存器模型（`ral/`）

- 模型由外部工具生成，`dv` 只读 `ral/*.sv`（按文件名排序，编在 design 之后、tb 之前）；`.rdl` 等描述文件不参与编译。
- `<dut>_ral extends dvstack_ral_base`：实现 `create_model()`（new + `build()`，必要时 `set_map_endianness()`）、`create_adapter()`、`get_sequencer()`（一般是总线 agent 的 `sqr`）；env 只在 `cfg.is_active` 时创建它。
- adapter 用 `dvstack_reg_adapter_base #(BUS_TXN)`：`provides_responses=0`，所以**总线 driver 必须在 `drive_item(req)` 里把响应写回 `req`**；不要关 sequencer 的 auto item recording（frontdoor 会挂在 `end` event 上）。
- backdoor 走 `uvm_hdl_*`（DPI）：`dv build` 在后端不支持时加 `+define+DVSTACK_NO_HDL_BACKDOOR`，此时 `backdoor=1` 直接 fatal。详见 `docs/ral_guide.md`。

## filelist

`uvm_lib.f` 路径相对 `hdl/uvm_lib/`；`dv build` 生成带绝对路径的合并 filelist `build/<dut>/<cfg>/files.f`，顺序固定：uvm_pkg → uvm_lib → components → design → ral → `<dut>_tb.f` → tests → 波形 bind 模块 → 退出 bind 模块（仅 Verilator）。
