#ifndef DVSTACK_C_PLAT_H
#define DVSTACK_C_PLAT_H

/* 仿真器可能用 C++ 编译器编译 .c，DPI 可见的符号必须保持 C linkage */
#ifdef __cplusplus
#define DVSTACK_C_API extern "C"
#else
#define DVSTACK_C_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define DV_STATUS_RUNNING 0
#define DV_STATUS_PASS    1
#define DV_STATUS_FAIL    2

/* 平台层契约：C 测试只调这三个函数，不感知仿真器。
   仿真侧由框架的 dvstack_c_plat.c 实现；FPGA/硅后用用户自己的实现替换，C 测试源码不动。 */
void         dv_write32(unsigned int addr, unsigned int data);
unsigned int dv_read32 (unsigned int addr);
void         dv_status  (int status);

#ifdef __cplusplus
}
#endif

#endif
