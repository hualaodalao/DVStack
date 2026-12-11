# refsub C 辅助 case

C 源码不含仿真器头，换掉平台层实现即可复用到 FPGA/硅后。完整说明见 docs/c_case_guide.md。

```
c_cases/refsub/
├── common/                      # 公共头（可选）
├── golden/*.c                   # C golden model：普通 C 函数，由 tb/refsub/** 里 import "DPI-C" 调用
└── selftest/<case>/<case>.c     # 自检查 C 测试：入口 int <case>_main(void)
```

- case 名 = 目录名 = 文件名 = `<dut>_tp<nn>_<mm>_c_<idx>`，与 `tests/refsub/c/<case>.sv` 一一对应
- 结论必须用 `dv_status(DV_STATUS_PASS | DV_STATUS_FAIL)` 回报；入口返回值只进日志，没回报 PASS 一律判 FAIL
- 平台 API：`#include "dvstack_c_plat.h"`，只用 `dv_write32` / `dv_read32` / `dv_status`
- DPI 可见的符号（入口与被 tb import 的 golden 函数）必须带 `DVSTACK_C_API`，`.c` 可能被 C++ 编译器编译
- 不得 include 仿真器头（`verilated*.h` / `svdpi.h` / `vpi.h` / `uvm_dpi.svh`），不得定义 `main`
