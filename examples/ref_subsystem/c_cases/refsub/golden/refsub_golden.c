/* refsub 配置寄存器的 C golden：只覆盖 ID / SCRATCH / CTRL / MAX_LEN 与未映射地址，不涉及 FIFO 数据。
   CTRL 的 flush 只影响 FIFO，golden 里无对应状态；STATUS 依赖 FIFO 计数，由 SV 影子模型负责。 */
#include "refsub_golden.h"
#include "refsub_regs.h"

static unsigned int scratch;

DVSTACK_C_API void refsub_model_write(unsigned int addr, unsigned int data) {
  if (addr == REFSUB_REG_SCRATCH) scratch = data;
}

DVSTACK_C_API unsigned int refsub_model_read(unsigned int addr) {
  switch (addr) {
    case REFSUB_REG_ID:      return REFSUB_ID_VALUE;
    case REFSUB_REG_SCRATCH: return scratch;
    case REFSUB_REG_CTRL:    return 0u;
    case REFSUB_REG_MAX_LEN: return REFSUB_MAX_LEN;
    default:                 return 0u;
  }
}
