/* TP-socdemo-01.01：两级描述符链搬运，链尾 done，目的区读回一致。
   激励与自检都在 C 侧；SV 只做被动观测，期望由联合检查器按观测推演。 */
#include "dvstack_c_plat.h"
#include "socdemo_drv.h"

#define SRC_OFF   0x000u
#define DST_OFF   0x100u
#define DESC0_OFF 0x200u
#define DESC1_OFF 0x210u
#define N_WORDS   8u

DVSTACK_C_API int socdemo_tp01_01_c_01_main(void) {
  unsigned int i;

  dv_status(DV_STATUS_RUNNING);

  if (dv_read32(SOCDEMO_REG_ID) != SOCDEMO_ID_VALUE) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  for (i = 0; i < N_WORDS; i++)
    dv_write32(socdemo_win(SRC_OFF + 4u * i), 0xA0000000u + i);

  socdemo_fill_desc(DESC0_OFF, SRC_OFF, DST_OFF, N_WORDS, DESC1_OFF);
  socdemo_fill_desc(DESC1_OFF, SRC_OFF, DST_OFF + 4u * N_WORDS, N_WORDS, 0u);

  dv_write32(SOCDEMO_REG_DESC, DESC0_OFF);
  socdemo_start(0u);

  if (socdemo_wait_done(4000u) != SOCDEMO_OK) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  for (i = 0; i < 2u * N_WORDS; i++) {
    if (dv_read32(socdemo_win(DST_OFF + 4u * i)) != (0xA0000000u + (i % N_WORDS))) {
      dv_status(DV_STATUS_FAIL);
      return -1;
    }
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
