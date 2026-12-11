/* socdemo 软件驱动：跨 dut 复用的 MMIO 访问与轮询约定，只依赖平台层三个函数。
   中断用轮询 IRQ_PEND 建模，同一份源码换掉平台层实现即可上 FPGA / 硅后。 */
#include "socdemo_drv.h"

unsigned int socdemo_win(unsigned int off) {
  return SOCDEMO_WIN_BASE + off;
}

void socdemo_fill_desc(unsigned int desc_off, unsigned int src, unsigned int dst,
                       unsigned int len, unsigned int next) {
  dv_write32(socdemo_win(desc_off), src);
  dv_write32(socdemo_win(desc_off + 4u), dst);
  dv_write32(socdemo_win(desc_off + 8u), len);
  dv_write32(socdemo_win(desc_off + 12u), next);
}

void socdemo_start(unsigned int irq_en) {
  dv_write32(SOCDEMO_REG_CTRL, SOCDEMO_CTRL_START | (irq_en ? SOCDEMO_CTRL_IRQ_EN : 0u));
}

/* 轮询 STATUS 直到 done；err 立即返回错误，轮询上限到了返回超时 */
int socdemo_wait_done(unsigned int max_polls) {
  unsigned int i;
  unsigned int st;
  for (i = 0; i < max_polls; i++) {
    st = dv_read32(SOCDEMO_REG_STATUS);
    if (st & SOCDEMO_STATUS_ERR) return SOCDEMO_ERR;
    if (st & SOCDEMO_STATUS_DONE) return SOCDEMO_OK;
  }
  return SOCDEMO_TIMEOUT;
}

int socdemo_wait_irq(unsigned int max_polls) {
  unsigned int i;
  for (i = 0; i < max_polls; i++) {
    if (dv_read32(SOCDEMO_REG_IRQPEND) & SOCDEMO_IRQ_PEND) return SOCDEMO_OK;
  }
  return SOCDEMO_TIMEOUT;
}

void socdemo_clear_irq(void) {
  dv_write32(SOCDEMO_REG_IRQPEND, SOCDEMO_IRQ_PEND);
}
