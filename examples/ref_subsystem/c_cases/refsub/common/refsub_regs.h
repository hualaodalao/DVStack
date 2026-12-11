#ifndef REFSUB_REGS_H
#define REFSUB_REGS_H

/* refsub APB3 配置寄存器：偏移与位定义，与 design/README.md 同源 */
#define REFSUB_REG_ID      0x00u
#define REFSUB_REG_SCRATCH 0x04u
#define REFSUB_REG_STATUS  0x08u
#define REFSUB_REG_CTRL    0x0Cu
#define REFSUB_REG_MAX_LEN 0x10u

#define REFSUB_ID_VALUE    0x52454653u
#define REFSUB_MAX_LEN     8u

#define REFSUB_STATUS_EMPTY       0x1u
#define REFSUB_STATUS_FULL        0x2u
#define REFSUB_STATUS_COUNT_SHIFT 8u

#define REFSUB_CTRL_FLUSH  0x1u

#endif
