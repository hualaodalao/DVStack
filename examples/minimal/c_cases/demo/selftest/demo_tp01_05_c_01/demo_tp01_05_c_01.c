/* 自检查 C 测试：经平台层写两个寄存器并读回核对，结论用 dv_status 回报。
   源码不含仿真器头，换掉平台层实现即可在 FPGA/硅后复用。 */
#include "dvstack_c_plat.h"

DVSTACK_C_API int demo_tp01_05_c_01_main(void) {
  unsigned int v;

  dv_status(DV_STATUS_RUNNING);

  dv_write32(3, 0x5Au);
  v = dv_read32(3);
  if (v != 0x5Au) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  dv_write32(5, 0xC3u);
  v = dv_read32(5);
  if (v != 0xC3u) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
