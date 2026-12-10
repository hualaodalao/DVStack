/* demo 寄存器堆的 C golden：与 DUT 同语义（8 个 8 位寄存器，写入按地址取模）。 */
#include "demo_regs.h"
#include "dvstack_c_plat.h"

static unsigned int shadow[DEMO_DEPTH];

DVSTACK_C_API void demo_model_write(unsigned int addr, unsigned int data) {
  shadow[addr % DEMO_DEPTH] = data & 0xFFu;
}

DVSTACK_C_API unsigned int demo_model_read(unsigned int addr) {
  return shadow[addr % DEMO_DEPTH];
}
