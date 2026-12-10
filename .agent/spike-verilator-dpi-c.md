# Spike：Verilator 5.050 上的 C 辅助 case 机制

环境：macOS arm64，Verilator 5.050，clang++（Verilator 用 `$(CXX)` 编译 `.c`）。
复现目录：`build/spike-dpi-c/`（gitignored，可随时删）。

## 结论

| 问题 | 结论 |
|---|---|
| `.c` 直接放命令行能否编译链接 | 能，但按 C++ 编译，符号按 C++ 修饰 |
| `-CFLAGS "-I<dir> -pthread"` / `-LDFLAGS "-pthread"` | 可用 |
| `export "DPI-C" task` 内含时序（直接或经类任务传递） | **不支持**：`%Error-UNSUPPORTED: Unsupported: Timing controls inside DPI-exported tasks`，`-Wno-UNSUPPORTED` 被拒（Unknown warning specified） |
| `export "DPI-C" task name(args);` 语法 | 报错，export 声明只接受标识符 |
| class 作用域内 `import "DPI-C"` | **语法错误**：`syntax error, unexpected STRING` |
| package 作用域 DPI import 即使从不调用 | **仍强制链接符号**（`Vtop_unused_pkg____Vdpiimwrap_unused_fn_TOP__unused_pkg`），缺失即链接失败 |
| 模块作用域内 `new <scoped class>()` | 报错 `Found definition of 'ctrl_impl' as a CLASS but expected a task/function` |
| 模块内 `new()`（无类型） | 静默构造了基类，虚调用落到基类默认实现（status=-1、循环立即退出），不报错 |
| 从未赋值的 package 变量做句柄 | **被常量折叠成 `VlNull`**：C++ 侧报 `member reference type 'VlNull' is not a pointer`，虚调用编译不过；必须用 class 作用域静态变量 + `get()`/`set()` |
| 注释行以 `verilator` 开头 | 被当 pragma 解析：`%Error-BADVLTPRAGMA: Unknown verilator comment`；注释措辞要避开这个词 |
| `input string` / `output int unsigned` 的 C 原型 | `const char*` / `unsigned int*`（`obj_dir/Vtop__Dpi.h` 权威） |
| `final` + DPI `_exit(0)` 退出钩子 | C 线程与 glue 存在时仍正常 |

## 定案机制

C 测试跑在独立 pthread 里；C 平台调用把请求投进互斥量+条件变量槽位后阻塞；SV 侧每拍轮询，
由 SV hook 完成耗时的总线事务；C 永不回调 SV。

```text
C 线程                     平台层(框架 C)                SV 桥(用户 hook)
c_entry() ─ dv_write32 ──> post(kind,addr,data) ──┐
              阻塞等 rsp_ready                    │  每拍 wait_tick()
                                                  └─> poll() 取请求 ──> c_write32(耗时)
                                              done(rdata) ──> 唤醒 C 线程 ──> 返回
dv_status(PASS/FAIL) ──> c_status                         bridge 结束前读 status 写进 metrics
```

DPI 可见符号必须带 C 链接（`.c` 按 C++ 编译）：框架头提供 `DVSTACK_C_API` 宏，C 侧用户入口与
golden 函数都要用它。

### DPI import 的落点（关键约束）

package 级 import 即使不被调用也强制链接，class 级 import 又是语法错误，所以 **uvm_lib 里不能
出现 DPI import**（否则没有 `c_cases/<dut>` 的仓库会链接失败）。定案：

- uvm_lib：`dvstack_c_ctrl_base`（纯虚基类，无 DPI）+ class 作用域静态句柄 `handle` 与 `get()` / `set()`；
- dv build 生成 `dvstack_c_ctrl_pkg.sv`（package 级 DPI import + 派生类 + 静态工厂 `create()`）；
- dv build 生成 `dvstack_c_ctrl_bind.sv`（`initial dvstack_c_ctrl_base::set(dvstack_c_ctrl_pkg::dvstack_c_ctrl_impl::create());` + `bind <top>`）；
- 桥在 run_phase 里 `wait (dvstack_c_ctrl_base::get() != null)` 后再启动 C 线程。

静态工厂是必须的：模块作用域 `new()` 会静默构造基类，模块作用域 `new pkg::cls()` 直接报错。
句柄不能用 package 变量：从未赋值的 package 变量会被常量折叠成 `VlNull`，虚调用在 C++ 侧编译不过。

## 复现命令（采用形态：class 作用域静态句柄）

```bash
cd build/spike-dpi-c
verilator --binary -j 4 -Wno-fatal -Wno-lint -Wno-width --assert --trace \
  --top-module top --Mdir obj_dir7 -o Vtop \
  base2.sv ctrl2_pkg.sv ctrl2_bind.sv top3.sv dvstack_exit.sv \
  plat.c dispatch.c c_test.c golden.c \
  -CFLAGS "-I$PWD -pthread" -LDFLAGS "-pthread"
./obj_dir7/Vtop
```

实测输出：

```text
SPIKE3: time=168 writes=1 reads=1 status=1 mem[3]=90
SPIKE3: golden read(3)=90 expect=90
- top3.sv:43: Verilog $finish
SPIKE: exit hook
```

反例（已验证会失败）：`unused.sv`（package 级未调用 import，链接缺 `_unused_fn`）、
`cls.sv`（class 级 import，语法错误）、`ctrl.sv`（模块内 `new()` 静默构造基类）、
`base.sv` + `ctrl_pkg.sv` + `ctrl_bind.sv` + `top2.sv`（package 变量句柄被折叠成 `VlNull`）。

## 不做

平台层用 pthread，**Windows/MSVC 不支持**；SystemC/TLM 桥不实现（只写说明）。
