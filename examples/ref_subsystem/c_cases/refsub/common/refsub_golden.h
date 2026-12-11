#ifndef REFSUB_GOLDEN_H
#define REFSUB_GOLDEN_H

#include "dvstack_c_plat.h"

/* C golden 的 SV / C 两侧共用声明；实现见 golden/refsub_golden.c */
DVSTACK_C_API void         refsub_model_write(unsigned int addr, unsigned int data);
DVSTACK_C_API unsigned int refsub_model_read(unsigned int addr);

#endif
