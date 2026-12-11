#ifndef SOCDEMO_DRV_H
#define SOCDEMO_DRV_H

#include "dvstack_c_plat.h"

/* socdemo APB3 寄存器与 SRAM 窗口：偏移与位定义，与 design/README.md 同源 */
#define SOCDEMO_REG_ID       0x0000u
#define SOCDEMO_REG_SCRATCH  0x0004u
#define SOCDEMO_REG_DESC     0x0008u
#define SOCDEMO_REG_CTRL     0x000Cu
#define SOCDEMO_REG_IRQPEND  0x0010u
#define SOCDEMO_REG_STATUS   0x0014u

#define SOCDEMO_WIN_BASE     0x1000u
#define SOCDEMO_WIN_LAST     0x1FFCu

#define SOCDEMO_ID_VALUE     0x534F4344u

#define SOCDEMO_CTRL_START   0x1u
#define SOCDEMO_CTRL_IRQ_EN  0x2u

#define SOCDEMO_IRQ_PEND     0x1u

#define SOCDEMO_STATUS_BUSY  0x1u
#define SOCDEMO_STATUS_DONE  0x2u
#define SOCDEMO_STATUS_ERR   0x4u

/* 描述符：SRAM 里的 4 个连续字（src / dst / len / next），偏移相对描述符首地址 */
#define SOCDEMO_DESC_WORDS   4u

#define SOCDEMO_OK           0
#define SOCDEMO_ERR         -1
#define SOCDEMO_TIMEOUT     -2

unsigned int socdemo_win(unsigned int off);
void         socdemo_fill_desc(unsigned int desc_off, unsigned int src, unsigned int dst,
                               unsigned int len, unsigned int next);
void         socdemo_start(unsigned int irq_en);
int          socdemo_wait_done(unsigned int max_polls);
int          socdemo_wait_irq(unsigned int max_polls);
void         socdemo_clear_irq(void);

#endif
