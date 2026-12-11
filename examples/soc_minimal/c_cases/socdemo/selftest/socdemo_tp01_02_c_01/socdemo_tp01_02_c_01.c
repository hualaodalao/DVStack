/* TP-socdemo-01.02：irq_en 打开后链结束产生中断；W1C 清中断后挂起位归零。
   中断用轮询建模：同一份代码在硅后行为一致，SV 侧另有被动 IRQ monitor 联合检查。 */
#include "dvstack_c_plat.h"
#include "socdemo_drv.h"

#define SRC_OFF  0x000u
#define DST_OFF  0x100u
#define DESC_OFF 0x200u
#define N_WORDS  8u

DVSTACK_C_API int socdemo_tp01_02_c_01_main(void) {
  unsigned int i;

  dv_status(DV_STATUS_RUNNING);

  for (i = 0; i < N_WORDS; i++)
    dv_write32(socdemo_win(SRC_OFF + 4u * i), 0xB0000000u + i);

  socdemo_fill_desc(DESC_OFF, SRC_OFF, DST_OFF, N_WORDS, 0u);
  dv_write32(SOCDEMO_REG_DESC, DESC_OFF);

  socdemo_clear_irq();
  socdemo_start(1u);

  if (socdemo_wait_irq(4000u) != SOCDEMO_OK) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }
  if (socdemo_wait_done(4000u) != SOCDEMO_OK) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  socdemo_clear_irq();
  if (dv_read32(SOCDEMO_REG_IRQPEND) != 0u) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  for (i = 0; i < N_WORDS; i++) {
    if (dv_read32(socdemo_win(DST_OFF + 4u * i)) != (0xB0000000u + i)) {
      dv_status(DV_STATUS_FAIL);
      return -1;
    }
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
