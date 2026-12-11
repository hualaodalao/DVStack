# C 辅助 case 使用指南

C 辅助 case 有两条用途：**C golden model** 经 DPI-C 挂进 scoreboard 参与比对；**自检查 C 测试**（激励与自检都在 C 侧）经框架状态寄存器回报 PASS/FAIL。
C 源码只依赖 `dvstack_c_plat.h`，不含任何仿真器头，换掉平台层实现即可复用到 FPGA/硅后。

机制约束与 spike 结论见 `.agent/spike-verilator-dpi-c.md`，规范条目见 `docs/framework_spec.md` §16。

---

## 1. 机制：C 跑在线程里，SV 每拍轮询

Verilator 5.050 **不支持**在 `export "DPI-C" task` 里消耗仿真时间（`%Error-UNSUPPORTED`），而 C 测试必须能等总线时序。
因此定案为"C 线程 + SV 轮询桥"：C 永不回调 SV，耗时的总线事务全部由 SV 侧用户 hook 完成。

```text
C 线程                        平台层（框架 C）                SV 桥（用户 hook）
<case>_main()
  dv_write32(addr,data) ──> post 请求并阻塞 ──┐
  dv_read32(addr)      ──> post 请求并阻塞 ──┤   每拍 wait_tick() 后 poll()
                                             │     kind=1 → c_write32(addr,data)
                                             │     kind=2 → c_read32(addr,rdata)
                                             └─── done(rdata) 唤醒 C 线程，C 返回
  dv_status(PASS|FAIL) ──> 平台层状态
                                             桥结束前读状态写进 dvstack_metrics::c_status
```

- 桥在 `run_phase` 里自己 raise/drop objection，C 线程跑完才结束仿真。
- uvm_lib 里**没有任何 DPI import**（package 级 import 即使不调用也强制链接符号，会让没有 `c_cases/<dut>` 的仓库链接失败）。
  DPI import 全部放在 `dv build` 生成的 `dvstack_c_ctrl_pkg.sv` 里，所以只有真的带 C 辅助 case 的仓库才会链接 C 符号。

---

## 2. 目录与契约

```
<user_repo>/
├── c_cases/<dut>/
│   ├── common/                     # 公共头（可选）
│   ├── golden/*.c                  # C golden model：普通 C 函数，由 tb/<dut>/** 里 import "DPI-C" 调用
│   └── selftest/<case>/<case>.c    # 自检查 C 测试；入口 int <case>_main(void)
├── c_cases/_shared/                # 跨 dut 复用的驱动（寄存器偏移、描述符填充、轮询）；不得定义 _main 入口
├── tests/<dut>/c/<case>.sv         # UVM 侧 case（agent 被动，激励来自桥）
└── tb/<dut>/env/<dut>_pkg.sv       # scoreboard import golden；env 建 <dut>_c_bridge
```

case 名 = 目录名 = 文件名 = `<dut>_tp<nn>_<mm>_c_<idx>`，四处必须一致（`selftest/<case>/`、`tests/<dut>/c/<case>.sv`、testplan 的 `cases:`、testlist 的 `test:`）。

`c_cases/<dut>/` 不存在时：dv 不生成任何 C 相关文件、不编译任何 C、`files.f` 与没有 C 辅助 case 时完全一致（`c_cases/_shared/` 也一并不参与）。

### 2.1 跨 dut 复用：`_shared`

同一仓库里多个 dut 共用一份驱动（寄存器偏移、描述符填充、状态轮询）时放在 `c_cases/_shared/`：

- 编译：`c_cases/_shared/**` 的 `.c` 与 `.h` 进编译命令行与 stamp；include 目录顺序为 `common` → `_shared` 根 → `_shared` 下含 `.h` 的子目录 → 各 `selftest/<case>/` → 包内 `hdl/c`。
- 只在 `c_cases/<dut>` 存在时参与，所以没有 C 辅助 case 的 dut 完全不受影响。
- 入口符号只属于 `selftest/<case>/`：`_shared` 下定义 `int <x>_main(` 会被 `dv lint` 的 C7 拦下；`_shared` 仍受 C1（仿真器头）/ C2（`main()`）/ C6（C linkage）约束。
- `_shared` 只做仓库内复用，不跨仓库、不做 C 侧包管理。

---

## 3. 你要写什么

### 3.1 平台 API（唯一契约）

`src/dvstack/hdl/c/dvstack_c_plat.h`：

```c
#define DV_STATUS_RUNNING 0
#define DV_STATUS_PASS    1
#define DV_STATUS_FAIL    2

void         dv_write32(unsigned int addr, unsigned int data);
unsigned int dv_read32 (unsigned int addr);
void         dv_status  (int status);
```

DPI 可见的符号必须带 `DVSTACK_C_API`（`.c` 会被仿真器用 C++ 编译器编译，不加就是 C++ 修饰名，链接失败）。

### 3.2 自检查 C 测试

```c
#include "dvstack_c_plat.h"

DVSTACK_C_API int demo_tp01_05_c_01_main(void) {
  unsigned int v;

  dv_status(DV_STATUS_RUNNING);

  dv_write32(3, 0x5Au);
  v = dv_read32(3);
  if (v != 0x5Au) {
    dv_status(DV_STATUS_FAIL);   // 不回报 PASS 一律判 FAIL
    return -1;
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
```

- 入口固定 `int <case>_main(void)`，返回 0/非 0 只进日志，**结论只认 `dv_status`**。
- 不得 include 仿真器头（`verilated*.h` / `svdpi.h` / `vpi.h` / `uvm_dpi.svh`），不得定义 `main`。
- `dv_write32` / `dv_read32` 是阻塞调用：请求投给 SV 桥后一直等到桥完成这次事务才返回。

### 3.3 C golden

普通 C 函数，签名由你的 DUT 语义决定（framework 不规定）：

```c
#include "demo_regs.h"
#include "dvstack_c_plat.h"

static unsigned int shadow[DEMO_DEPTH];

DVSTACK_C_API void demo_model_write(unsigned int addr, unsigned int data) {
  shadow[addr % DEMO_DEPTH] = data & 0xFFu;
}
DVSTACK_C_API unsigned int demo_model_read(unsigned int addr) {
  return shadow[addr % DEMO_DEPTH];
}
```

在 `tb/<dut>/env/<dut>_pkg.sv` 里 package 级 import，并在 scoreboard 的 `compare()` 里调用（示例见 `examples/minimal/tb/demo/env/demo_pkg.sv`）。

### 3.4 SV 侧 case

```systemverilog
class demo_tp01_05_c_01 extends dvstack_base_test;
  `uvm_component_utils(demo_tp01_05_c_01)
  // …
  virtual function void set_config();
    cfg.is_active = 0;              // 总线由桥驱动，agent 只留 monitor
  endfunction

  virtual function void build_env();
    // 建 env、赋 vif / cr_vif（clk_rst_vif 由基类在 build_env() 之前取好）
  endfunction

  virtual task run_test_sequence(uvm_phase phase);
  endtask                           // 激励由桥在自己的 run_phase 里跑完
endclass
```

case 文件不需要引用 `<case>_main`：桥在 `build_phase` 里按 `cfg.test_id` 推出入口名 `{test_id}_main`。

### 3.5 桥子类（`dvstack_c_bridge_base`）

```systemverilog
class demo_c_bridge extends dvstack_c_bridge_base;
  `uvm_component_utils(demo_c_bridge)
  virtual demo_if vif;
  virtual dvstack_clk_rst_if cr_vif;
  demo_scoreboard sb;

  virtual task wait_ready();                        // 启动 C 线程前的等待
    wait (cr_vif.rst_n === 1'b1);
  endtask
  virtual task wait_tick();                         // 一拍的长度
    @(negedge vif.clk);
  endtask
  virtual task c_write32(int unsigned addr, int unsigned data);
    sb.exp_imp.write(expected_txn);                 // 期望事务照 driver 的方式进 scoreboard
    // 按本接口时序驱动总线
  endtask
  virtual task c_read32(int unsigned addr, output int unsigned data);
    // 按本接口时序完成一次读
  endtask
endclass
```

四个 hook 的分工：`wait_ready` 等复位；`wait_tick` 定义"一拍"（桥每拍 poll 一次）；`c_write32` / `c_read32` 完成一次**耗时**的总线事务（桥在调用期间不会 poll 下一个请求）。
env 在 `create_components()` 里创建桥并直接赋 `cfg`（`cbridge.cfg = cfg`，显式句柄，不走 config_db）。

### 3.6 登记

- testplan：testpoint 的 `method:` 含 `c`，`cases:` 列出 case 名。
- testlist：加 `- test: <case>` + `tp: <TP-id>`。
- `dv testplan check` / `dv lint` 通过后再跑。

---

## 4. dv 做什么

`dv build`（`c_cases/<dut>/` 存在时）：

| 产物 | 内容 |
|---|---|
| `build/<dut>/<cfg>/dvstack_c_ctrl_pkg.sv` | package 级 DPI import（6 个平台符号）+ `dvstack_c_ctrl_impl` + 静态工厂 `create()` |
| `build/<dut>/<cfg>/dvstack_c_ctrl_bind.sv` | `initial` 里注册句柄 + `bind <top>` |
| `build/<dut>/<cfg>/dvstack_c_dispatch.c` | 入口分发表（`strcmp` 匹配 `<case>_main`），桥按名字启动 C 线程 |

- C 源（`c_cases/<dut>/**/*.c` + 框架 `dvstack_c_plat.c` + 生成的 dispatch）**走编译命令行参数，不进 `files.f`**；include 目录顺序固定为 `common` → 各 `selftest/<case>/` → 包内 `hdl/c`。
- C 源与头文件都进 `.build_stamp`：改 C 代码或头文件都会触发重编，不改则 `build: up to date`。
- 后端契约：`Backend.c_supported` / `require_c()` / `c_build_args(sources, include_dirs)`。Verilator 实现为 `[<每个 .c>, "-CFLAGS", "-I… -pthread", "-LDFLAGS", "-pthread"]`；VCS 同形但**未验证**；其它后端报"未实现 C 辅助 case"。

`dv lint` 的 C 规则（ERROR 阻断 build）：

| # | 规则 | 级别 |
|---|---|---|
| C1 | `c_cases/` 下 include 仿真器头 | ERROR |
| C2 | `c_cases/` 下定义 `main` | ERROR |
| C3 | `selftest/<case>/`：目录名必须是本 dut 的 c case、`<case>.c` 定义 `int <case>_main(`、`tests/<dut>/c/<case>.sv` 存在 | ERROR |
| C4 | `import "DPI-C"` 只允许出现在 `tb/<dut>/**` 与 `tests/<dut>/c/**` | ERROR |
| C5 | `golden/` 下的 C 文件没有任何函数被 `tb/<dut>/` import | WARN |
| C6 | DPI 可见符号（tb import 的函数与 `<case>_main`）没有 C linkage（缺 `DVSTACK_C_API` / `extern "C"`） | ERROR |
| — | `tests/<dut>/c/<case>.sv` 没有对应的 `selftest/<case>/<case>.c`（桥会一直等到超时） | ERROR |

---

## 5. 判定

- 桥在 C 线程结束后把状态写进 `dvstack_metrics::c_status`（-1 未回报 / 0 RUNNING / 1 PASS / 2 FAIL）。
- `dvstack_base_test::report_phase`：`c_status == FAIL` → FAIL；case 名 kind 为 `c` 且 `c_status != PASS` → FAIL（`uvm_error`："c case 未回报状态"）；`result.yaml` 多一行 `c_status: <n>`；`DV_RESULT` 行格式不变。
- `flow/run.py` 另有一道独立检查：case 文件在 `tests/<dut>/c/` 下而 `result.yaml` 的 `c_status` 不是 1 时，即使 SV 侧判了 PASS 也强制 FAIL（不依赖 SV 按名字识别）。

---

## 6. 五分钟跑通（`examples/minimal`）

```bash
cd examples/minimal
dv lint                                   # 含 C1–C6
dv build --dut demo --config cfg_example  # 生成 ctrl pkg/bind + dispatch，编译 C 源
dv run -t demo_tp01_05_c_01 --config cfg_example
```

日志里应看到桥的 info 行与 `DV_RESULT` 行：

```text
UVM_INFO … [DVSTACK] c bridge: entry=demo_tp01_05_c_01_main rc=0 status=1
DV_RESULT: TEST=demo_tp01_05_c_01 CONFIG=cfg_example SEED=1 STATUS=PASS
```

`regress/results/runs/demo/cfg_example/demo_tp01_05_c_01_s1/result.yaml` 含 `c_status: 1`。

负向自检（都应 FAIL、退出码 1）：golden 期望值改错 → scoreboard mismatch；C 里 `dv_status(DV_STATUS_FAIL)`；C 完全不回报状态。

---

## 7. 排错

| 症状 | 原因 |
|---|---|
| 链接报 `Undefined symbols … _<fn>` | 少了 `DVSTACK_C_API`（C6 会先拦住），或 uvm_lib 里出现了 DPI import |
| 仿真卡到 timeout，桥没有 info 行 | `selftest/<case>/<case>.c` 缺失或入口名不符（反向规则 / C3 会先拦住） |
| 桥启动了但 `writes=0 reads=0 status=-1` | 入口名与 `<case>_main` 不一致（dispatch 返回 -1），或 case 名 kind 段不是 `c` |
| `c_status: -1` 且 SV 侧却判了 PASS | 桥没把 C 状态写进 metrics（`is_c_case` 没识别出 case 名）；`flow/run.py` 按 case 文件位置强制 FAIL，不会漏过 |
| C 事务时序错乱 | `wait_tick()` 的一拍定义与总线时序不一致；桥每拍只 poll 一次 |
| 改了 C 头文件没重编 | 只有 `c_cases/<dut>/` 与 `c_cases/_shared/` 下的源与头进 stamp；放在别处的头不会被跟踪 |

---

## 8. 复用到 FPGA / 硅后

C 测试源码不动，只替换平台层实现：自己写一份 `dvstack_c_plat.c`（`dv_write32` / `dv_read32` 打到真实 MMIO 地址，`dv_status` 写真实状态寄存器或内存标记），用同样的 `dvstack_c_plat.h` 编译即可。
SoC 级（真实 CSR）形态见 `docs/soc_guide.md` 与主计划 S11。

### 8.1 中断一律用轮询

平台 API 只有 `dv_write32` / `dv_read32` / `dv_status`，没有事件通道。所以中断写成 **C 侧轮询状态寄存器**
（`STATUS.done` / `IRQ_PEND`），SV 侧的被动 IRQ monitor 只做计数比对：

```c
while (polls-- > 0) { if (dv_read32(SOCDEMO_REG_IRQPEND) & SOCDEMO_IRQ_PEND) break; }
dv_write32(SOCDEMO_REG_IRQPEND, SOCDEMO_IRQ_PEND);   /* W1C 清中断 */
```

不用"SV 读 hook 里阻塞等中断"：机制上可行（`post()` 阻塞到 `done()`，hook 可以消耗仿真时间），
但同一份 C 代码在硅后行为会不同；轮询写法原样上 FPGA / 硅后。轮询必须带上限，超时 `dv_status(DV_STATUS_FAIL)`。

---

## 9. 不做

- **SystemC / TLM 桥**：只做说明，不实现、不引入依赖（SystemC 仅用于性能建模，不做签核）。
- 不生成 C 代码、不引入 C 侧构建系统（CMake/Makefile）；不新增 toolchain 组、不校验 C 编译器版本。
- 不做 C 侧覆盖率、不做 C 侧随机；不按 case 编译 C 源（build 是 per (dut,cfg)，回归一次编译跑多个 case）。
- 不规定 golden 的函数签名；不改 `DV_RESULT` 行格式；不要求 DUT 提供状态寄存器。
- 平台层用 pthread：**Windows/MSVC 不支持**；VCS 侧只实现未验证。
