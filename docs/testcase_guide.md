# testcase 编写规范

> 前提：UVM 骨架（`hdl/uvm_lib`）已落地（S3）；本文的类名/hook 以 spec §6 与 `hdl/uvm_lib/README.md` 为准。

---

## 1. 文件与目录

- 路径：`tests/<dut>/<kind-dir>/<case>.sv`，kind-dir：`directed` / `random` / `c` / `formal`
- 文件名 = case 名 = `<dut>_tp<nn>_<mm>_<kind>_<idx>`，例如 `workerbee_tp01_01_rand_01.sv`
- 一个文件一个 test 类（UVM case）；formal 文件一组 property
- `tests/` 下只放 case；公共 sequence、ref model、scoreboard 放 `tb/<dut>/env/`

---

## 2. UVM case 结构（dir / rand）

```systemverilog
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import workerbee_pkg::*;

class workerbee_tp01_01_rand_01 extends dvstack_base_test;   // 必须继承 dvstack_base_test
  `uvm_component_utils(workerbee_tp01_01_rand_01)

  function new(string name = "workerbee_tp01_01_rand_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  // hook：返回 DUT 的 cfg（继承 dvstack_cfg_base），基类负责 load()
  virtual function dvstack_cfg_base create_cfg();
    return workerbee_cfg::type_id::create("cfg");
  endfunction

  // hook：只在这里建 env，不覆盖 build_phase；vif 由 top 经 config_db 下发（scope uvm_test_top，精确 key）
  virtual function void build_env();
    workerbee_env denv;
    virtual workerbee_if vif;
    if (!uvm_config_db #(virtual workerbee_if)::get(this, "", "vif", vif)) `uvm_fatal("WB", "no vif")
    denv = workerbee_env::type_id::create("env", this);
    denv.vif = vif;
    env = denv;
  endfunction

  // hook：dvstack_base_test 允许的唯一 run 钩子（复位已释放后调用，objection 由基类管）
  virtual task run_test_sequence(uvm_phase phase);
    my_vseq seq = my_vseq::type_id::create("seq");
    seq.start(env.vseqr);                 // 经 virtual sequencer 启动
  endtask
endclass
```

硬规则：
1. test 继承 `dvstack_base_test`，env 继承 `dvstack_base_env`，虚拟序列继承 `dvstack_base_sequence`。
2. 不覆盖 phase 方法；不直接调 `run_test()`、`$finish`、`$fatal`。
3. 不在 case 里写 `+plusarg` 字面量、`` `宏 ``、参数；config 由 dv 传入，tb config 的 `plusargs:` 在 cfg 类的 `apply_cfg()` 里经 `dvstack_plusargs::get_cfg_int/str` 读取。
3. sequence 经 `env.vseqr` 启动，不直接 `start` 到 agent sequencer。
4. 每个 case 必须有自检路径：scoreboard 自动比对或 case 内显式检查；最终由基类输出 `DV_RESULT` 行。
5. 不写硬编码路径；波形/日志位置由 dv 决定。

---

## 3. 四类 case 的要点

| kind | 适用 | 结构 | 自检 |
|---|---|---|---|
| dir（directed） | 边界、特定序列、寄存器 | 固定 sequence，无随机 | scoreboard + 显式断言 |
| rand（constrained-random） | 收敛、覆盖 | `uvm_do_with`/随机 sequence；seed 由 dv 传 | scoreboard + 覆盖率 |
| c（C-driven） | 软件/集成、算法对照 | C golden 经 DPI-C 供 scoreboard；自检查 C 测试经状态寄存器回报 | C 测试 PASS/FAIL 寄存器 + 联合 scoreboard |
| formal | 控制逻辑、连接性 | property（immediate assertion 起步） | sby proof/CEX |

C golden 骨架放 `c_cases/<dut>/golden/`，自检查 C 测试放 `c_cases/<dut>/selftest/<case>/<case>.c`，公共头放 `c_cases/<dut>/common/`。

### 3.1 c case 的四件套（S5 已实现）

1. **C 测试**：`c_cases/<dut>/selftest/<case>/<case>.c`，入口 `int <case>_main(void)`；只用 `dv_write32` / `dv_read32` / `dv_status`（`#include "dvstack_c_plat.h"`）；结论必须 `dv_status(DV_STATUS_PASS | DV_STATUS_FAIL)`；DPI 可见符号带 `DVSTACK_C_API`；不 include 仿真器头、不定义 `main`。
2. **SV case**：`tests/<dut>/c/<case>.sv`，在 `set_config()` 里 `cfg.is_active = 0`（总线由桥驱动，agent 只留 monitor），`run_test_sequence()` 留空（桥自己管 objection）；不需要引用 `<case>_main`。
3. **桥**：`tb/<dut>/env/` 里写 `dvstack_c_bridge_base` 子类，只实现 `wait_ready()` / `wait_tick()` / `c_write32()` / `c_read32()` 四个 hook；env 在 `create_components()` 里创建并直接赋 `cfg`，期望事务照 driver 的方式写 `sb.exp_imp`。
4. **登记**：testplan 的 `method:` 含 `c` 且 `cases:` 列出该 case，testlist 带 `tp`；`dv lint` 会检查 C1–C6 与"c case 必须有 selftest 入口"。

完整说明与排错见 `docs/c_case_guide.md`。

---

## 4. 覆盖率登记

- covergroup 命名 `cg_<dut>_tp<nn>_<mm>`，在 `dvstack_coverage_base` 子类中定义，`sample()` 由 monitor 触发。
- 在 testplan 对应 testpoint 的 `coverage:` 下列出要用的 coverpoint，如 `cg_workerbee_tp01_01.burst_len`；S8 按名字对账。
- 没有 coverage 的 testpoint 必须有 scoreboard 检查，否则 review 不通过。

---

## 5. 登记流程

1. 新 case 文件按 §1 命名。
2. 在 `testplan/<dut>_testplan.yaml` 对应 testpoint 的 `cases:` 加名字，kind 必须在 `method` 中。
3. `dv testplan check` 通过。
4. 加入 `regress/testlists/<dut>_<tier>.yaml`（带 `tp` 字段）。
5. 跑 `dv run -t <case>`，确认日志末尾 `DV_RESULT: ... STATUS=PASS`。

模板：`dv init` 会生成一个 random case 示例；其他 kind 的骨架在 framework `templates/testcase/`。
