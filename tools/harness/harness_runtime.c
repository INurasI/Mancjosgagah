/*
 * harness_runtime.c — фейковый рантайм для изолированного харнесса
 * ресемплера (трек A, ф17t). Реализует контракт HEADER_PREAMBLE лифтера
 * (ppu_recomp.h): shadow-память гостя + no-op барьеры + заглушки extern-глоблов.
 *
 * Гостевая память: плоский массив (raw guest bytes, big-endian интерпретация —
 * vm_read32 и т.п. делают bswap). Inline fast paths отключены
 * (vm_inline_ok=0), поэтому весь код идёт через out-of-line vm_read/vm_write.
 */
#define PPU_NO_INLINE_LOADS 1
#include "ppu_recomp.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define HARNESS_VM_SIZE 0x40000000ull /* 1 GB плоского гостевого адресного пространства (calloc, ленивые страницы) */

static uint8_t* g_vmem;
uint8_t* vm_base;            /* inline-пути выключены, но указатель должен существовать */

__attribute__((constructor)) static void harness_vmem_init(void)
{
    g_vmem = calloc(1, HARNESS_VM_SIZE);
    if (!g_vmem) { fprintf(stderr, "[harness] calloc(%llu) fail\n", (unsigned long long)HARNESS_VM_SIZE); exit(4); }
    vm_base = g_vmem;
}

int      vm_inline_ok       = 0;  /* 0 = все доступы через vm_read/vm_write (диагностика включена всегда) */
int      vm_inline_st_ok    = 0;
uint32_t ppu_vm_size        = (uint32_t)HARNESS_VM_SIZE;
uint32_t ppu_hle_inject_base = 0;
uint32_t g_barrier_sync_watch = 0;
uint32_t g_null_sweep_hi     = 0;
const unsigned char* g_spu_coh_bits = 0;

uint8_t vm_read8(uint64_t addr)
{
    if (addr >= HARNESS_VM_SIZE) { fprintf(stderr, "[harness] OOB read8  0x%llx\n", (unsigned long long)addr); return 0; }
    return g_vmem[addr];
}
uint16_t vm_read16(uint64_t addr)
{
    if (addr + 1 >= HARNESS_VM_SIZE || addr + 1 < addr) { fprintf(stderr, "[harness] OOB read16 0x%llx\n", (unsigned long long)addr); return 0; }
    uint16_t v; memcpy(&v, g_vmem + addr, 2); return __builtin_bswap16(v);
}
uint32_t vm_read32(uint64_t addr)
{
    if (addr + 3 >= HARNESS_VM_SIZE || addr + 3 < addr) { fprintf(stderr, "[harness] OOB read32 0x%llx\n", (unsigned long long)addr); return 0; }
    uint32_t v; memcpy(&v, g_vmem + addr, 4); return __builtin_bswap32(v);
}
uint64_t vm_read64(uint64_t addr)
{
    if (addr + 7 >= HARNESS_VM_SIZE || addr + 7 < addr) { fprintf(stderr, "[harness] OOB read64 0x%llx\n", (unsigned long long)addr); return 0; }
    uint64_t v; memcpy(&v, g_vmem + addr, 8); return __builtin_bswap64(v);
}
void vm_write8(uint64_t addr, uint8_t val)
{
    if (addr >= HARNESS_VM_SIZE) { fprintf(stderr, "[harness] OOB write8  0x%llx\n", (unsigned long long)addr); return; }
    g_vmem[addr] = val;
}
void vm_write16(uint64_t addr, uint16_t val)
{
    if (addr + 1 >= HARNESS_VM_SIZE || addr + 1 < addr) { fprintf(stderr, "[harness] OOB write16 0x%llx\n", (unsigned long long)addr); return; }
    uint16_t be = __builtin_bswap16(val); memcpy(g_vmem + addr, &be, 2);
}
void vm_write32(uint64_t addr, uint32_t val)
{
    if (addr + 3 >= HARNESS_VM_SIZE || addr + 3 < addr) { fprintf(stderr, "[harness] OOB write32 0x%llx\n", (unsigned long long)addr); return; }
    uint32_t be = __builtin_bswap32(val); memcpy(g_vmem + addr, &be, 4);
}
void vm_write64(uint64_t addr, uint64_t val)
{
    if (addr + 7 >= HARNESS_VM_SIZE || addr + 7 < addr) { fprintf(stderr, "[harness] OOB write64 0x%llx\n", (unsigned long long)addr); return; }
    uint64_t be = __builtin_bswap64(val); memcpy(g_vmem + addr, &be, 8);
}
int ppu_stwcx32(uint64_t addr, uint32_t expected, uint32_t val) { (void)expected; vm_write32(addr, val); return 1; }
int ppu_stdcx64(uint64_t addr, uint64_t expected, uint64_t val) { (void)expected; vm_write64(addr, val); return 1; }

/* Трямполин-механизм и HLE-диспетчер: контракт SOURCE_PREAMBLE лифтера.
 * g_trampoline_fn — TLS-указатель, установленный callee; DRAIN_TRAMPOLINE
 * (в generated-C) его опустошает. ps3_hle_call вызывают import-стабы:
 * в харнессе логируем NID и возвращаемся (caller прочитает нули shadow-VM). */
__thread void (*g_trampoline_fn)(void*) = 0;
ppu_context* g_active_ctx = 0;

void ps3_hle_call(unsigned int nid, ppu_context* ctx)
{
    fprintf(stderr, "[harness] ps3_hle_call nid=0x%08X (заглушка: no-op)\n", nid);
}

void lv2_syscall(ppu_context* ctx)
{
    fprintf(stderr, "[harness] lv2_syscall num=%llu (заглушка: no-op)\n",
            (unsigned long long)ctx->gpr[11]);
}

/* Косвенный вызов (bctrl): адрес цели в ctr; реестр адрес->функция в харнессе =
 * function_table generated-C. Незарегистрированные адреса логируются. */
/* function_table — weak: при gc-линковке (без чанка с таблицей) NULL. */
extern const func_entry function_table[] __attribute__((weak));
extern const uint64_t  function_table_count __attribute__((weak));

void ps3_indirect_call(ppu_context* ctx)
{
    const uint32_t tgt = (uint32_t)ctx->ctr;
    if (function_table && function_table_count) {
        for (uint64_t i = 0; i < function_table_count; i++) {
            if ((uint32_t)function_table[i].addr == tgt) { function_table[i].func(ctx); return; }
        }
    }
    fprintf(stderr, "[harness] ps3_indirect_call: цель 0x%08X вне function_table (no-op)\n", tgt);
}

void ps3_hle_register_ctx(uint32_t nid, const char* name, void (*fn)(ppu_context*))
{
    (void)nid; (void)name; (void)fn;   /* sink: регистрации HLE-стабов не диспетчеризуем */
}

uint32_t prx_resolve_export(uint32_t nid)
{
    (void)nid;
    return 0;   /* «PRX не загружен»: все импорты идут через ps3_hle_call-заглушку */
}

/* Загрузка образа: подготовка shadow-VM из ELF-образа модуля (vaddr→offset).
 * Для ресемплера обычно не нужна (ресемплер читает только свои структуры,
 * подложенные харнессом), но оставлена для фейда-эталона из реальных банков. */
int harness_load_image(const char* path, uint64_t vaddr)
{
    FILE* f = fopen(path, "rb");
    if (!f) return -1;
    size_t n = fread(g_vmem + (size_t)vaddr, 1, HARNESS_VM_SIZE - vaddr, f);
    fclose(f);
    fprintf(stderr, "[harness] image %s -> vaddr 0x%llx (%zu bytes)\n", path, (unsigned long long)vaddr, n);
    return 0;
}
