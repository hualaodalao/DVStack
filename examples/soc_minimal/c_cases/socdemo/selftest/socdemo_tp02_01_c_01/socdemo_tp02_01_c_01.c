/* TP-socdemo-02.01：CPU 窗口写与 DMA 写交错（区域不重叠），末尾全量读回一致。
   两个主端口的访问在总线上交错，影子 SRAM 按观测顺序应用，末尾由联合检查器判一致性。 */
#include "dvstack_c_plat.h"
#include "socdemo_drv.h"

#define SRC_OFF  0x000u
#define DST_OFF  0x100u
#define CPU_OFF  0x200u
#define DESC_OFF 0x300u
#define N_WORDS  16u

DVSTACK_C_API int socdemo_tp02_01_c_01_main(void) {
  unsigned int i;

  dv_status(DV_STATUS_RUNNING);

  for (i = 0; i < N_WORDS; i++)
    dv_write32(socdemo_win(SRC_OFF + 4u * i), 0xC0000000u + i);

  socdemo_fill_desc(DESC_OFF, SRC_OFF, DST_OFF, N_WORDS, 0u);
  dv_write32(SOCDEMO_REG_DESC, DESC_OFF);
  socdemo_start(0u);

  /* DMA 搬运期间 CPU 继续写另一块区域 */
  for (i = 0; i < N_WORDS; i++)
    dv_write32(socdemo_win(CPU_OFF + 4u * i), 0xD0000000u + i);

  if (socdemo_wait_done(8000u) != SOCDEMO_OK) {
    dv_status(DV_STATUS_FAIL);
    return -1;
  }

  for (i = 0; i < N_WORDS; i++) {
    if (dv_read32(socdemo_win(DST_OFF + 4u * i)) != (0xC0000000u + i)) {
      dv_status(DV_STATUS_FAIL);
      return -1;
    }
    if (dv_read32(socdemo_win(CPU_OFF + 4u * i)) != (0xD0000000u + i)) {
      dv_status(DV_STATUS_FAIL);
      return -1;
    }
  }

  dv_status(DV_STATUS_PASS);
  return 0;
}
