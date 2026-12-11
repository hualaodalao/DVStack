/* TP-socdemo-02.02（负向）：CPU 先写目的区，DMA 随后又写同一批字。
   C 侧自检本身通过，失败来自 SV 侧联合检查器报出的写冲突——case 必须判 FAIL。 */
#include "dvstack_c_plat.h"
#include "socdemo_drv.h"

#define SRC_OFF  0x000u
#define DST_OFF  0x100u
#define DESC_OFF 0x200u
#define N_WORDS  8u

DVSTACK_C_API int socdemo_tp02_02_c_01_main(void) {
  unsigned int i;

  dv_status(DV_STATUS_RUNNING);

  for (i = 0; i < N_WORDS; i++)
    dv_write32(socdemo_win(SRC_OFF + 4u * i), 0xE0000000u + i);

  for (i = 0; i < N_WORDS; i++)
    dv_write32(socdemo_win(DST_OFF + 4u * i), 0xF0000000u + i);

  socdemo_fill_desc(DESC_OFF, SRC_OFF, DST_OFF, N_WORDS, 0u);
  dv_write32(SOCDEMO_REG_DESC, DESC_OFF);
  socdemo_start(0u);

  if (socdemo_wait_done(4000u) != SOCDEMO_OK) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  for (i = 0; i < N_WORDS; i++) {
    if (dv_read32(socdemo_win(DST_OFF + 4u * i)) != (0xE0000000u + i)) {
      dv_status(DV_STATUS_FAIL);
      return -1;
    }
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
