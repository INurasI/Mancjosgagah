/* Мини-корпус для e2e-теста харнесса: форма generated-C лифтера
 * (SOURCE_PREAMBLE #include + static inline helpers опущены — проверяем
 * только контракты заголовка: ppu_context, function_table, vm_read/vm_write). */
#include "ppu_recomp.h"

void func_00000001(ppu_context* ctx) {
    /* аккумулятор фейда: fpr0 += fpr1 (проверяемая семантика) */
    ctx->fpr[0] = ctx->fpr[0] + ctx->fpr[1];
    /* запись в гостевую память по маркерному r3: проверка vm_write */
    vm_write32(ctx->gpr[3], 0xDEADBEEFu);
}

/* Function table (форма _table_lines лифтера) */
const func_entry function_table[] = {
    { 0x00000001ULL, func_00000001, "func_00000001" },
    { 0, NULL, NULL }
};
const uint64_t function_table_count = 1;
