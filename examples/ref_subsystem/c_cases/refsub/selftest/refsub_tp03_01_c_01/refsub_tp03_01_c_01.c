/* 自检查 C 测试：读 ID / MAX_LEN 核对常量，写 SCRATCH 若干值并读回与 golden 比对，再读未映射地址。
   源码不含仿真器头，换掉平台层实现即可在 FPGA/硅后复用。 */
#include "dvstack_c_plat.h"
#include "refsub_golden.h"
#include "refsub_regs.h"

#define UNMAPPED_ADDR 0x20u

DVSTACK_C_API int refsub_tp03_01_c_01_main(void) {
  static const unsigned int scratch_vals[] = {
      0x00000000u, 0xFFFFFFFFu, 0xA5A55A5Au, 0x12345678u};
  unsigned int i;

  dv_status(DV_STATUS_RUNNING);

  if (dv_read32(REFSUB_REG_ID) != REFSUB_ID_VALUE) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }
  if (dv_read32(REFSUB_REG_MAX_LEN) != REFSUB_MAX_LEN) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  for (i = 0; i < sizeof(scratch_vals) / sizeof(scratch_vals[0]); i++) {
    dv_write32(REFSUB_REG_SCRATCH, scratch_vals[i]);
    refsub_model_write(REFSUB_REG_SCRATCH, scratch_vals[i]);
    if (dv_read32(REFSUB_REG_SCRATCH) != refsub_model_read(REFSUB_REG_SCRATCH)) {
      dv_status(DV_STATUS_FAIL);
      return -1;
    }
  }

  if (dv_read32(UNMAPPED_ADDR) != refsub_model_read(UNMAPPED_ADDR)) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
