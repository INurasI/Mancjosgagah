/*
 * harness_main.c — изолированный харнесс ресемплера (трек A, ф17t).
 *
 * Цель: доказать/опровергнуть, что func_0062A8E0 (зззз-ресемплер) при
 * правильном ABI выдаёт non-zero выход. Режимы:
 *
 *   abi       — ABI-зонд: вызывает функцию с маркерными r3..r8, печатает
 *               финальные GPR/FPR/CR и сколько байт функция записала/прочитала
 *               (учёт через wrapping-счётчики vm_read/vm_write в адресном
 *               окне параметра).
 *   call      — прогон: r3/r4/r5/r6 из аргументов, N итераций, печать FPR0
 *               (аккумулятор фейда по BUGS ф18) и счётчиков доступа к памяти.
 *   ref94     — синтез 94-Гц зззз-эталона: 280 отсчётов по фейд-кривой
 *               [0, x/2, x] (BUGS ф18) для сравнения с выходом функции.
 *
 * Сборка (после распаковки lift-src.zip):
 *   python3 tools/build_harness_header.py liftsrc liftsrc/ppu_recomp.h
 *   cc -O2 -o harness tools/harness/harness_runtime.c tools/harness/harness_main.c \
 *      <lift-src>/modules/.../ppu/*.cpp <lift-src>/ppu_hle_nids.cpp -I lift-src -lm
 */
#define PPU_NO_INLINE_LOADS 1
#include "ppu_recomp.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* из harness_runtime.c */
#ifdef __cplusplus
extern "C" {
#endif
extern int harness_load_image(const char* path, uint64_t vaddr);
/* fallback: полная function_table generated-C (не манглируется — C-символы);
 * weak: при gc-линковке без чанка таблицы резолвится в 0/NULL.
 * Объявлено на уровне файла: в C++ локальный extern игнорирует weak. */
extern const func_entry function_table[] __attribute__((weak));
extern const uint64_t  function_table_count __attribute__((weak));
#ifdef __cplusplus
}
#endif

/* маркерные значения, чтобы увидеть, какие GPR функция трактует как
 * указатели (записи/чтения в окне) и какие как счётчики */
#define MARK_R3 0x10000000ull
#define MARK_R4 0x10010000ull
#define MARK_R5 0x10020000ull
#define MARK_R6 0x10030000ull
#define MARK_R7 0x10040000ull
#define MARK_R8 0x10050000ull

static ppu_context g_ctx;

static void ctx_init(void)
{
    memset(&g_ctx, 0, sizeof g_ctx);
    /* TOC (r2) и r13 — стандартные точки DataTOC/small-data у PPU ABI.
     * Кладём в зону shadow-VM, чтобы TOC-относительные загрузки читали нули,
     * а не падали OOB. */
    g_ctx.gpr[2]  = 0x20000000;  /* TOC base */
    g_ctx.gpr[13] = 0x20080000;  /* small data area */
    g_ctx.gpr[1]  = 0x20100000;  /* sp */
}

static void ctx_abi_marks(void)
{
    g_ctx.gpr[3] = MARK_R3;
    g_ctx.gpr[4] = MARK_R4;
    g_ctx.gpr[5] = MARK_R5;
    g_ctx.gpr[6] = MARK_R6;
    g_ctx.gpr[7] = MARK_R7;
    g_ctx.gpr[8] = MARK_R8;
}

typedef void (*func_t)(ppu_context*);

/* Известные точки входа зззз-цепочки: weak extern — если чанк с функцией не
 * слинкован, указатель NULL (линкер с --gc-sections оставляет только
 * замыкание вызванного харнессом). function_table при gc-линковке НЕ тянем:
 * она ссылается на все 34.5K функций и раздувает бинарь до всего лифта. */
extern void func_0062A8E0(ppu_context*) __attribute__((weak)); /* зззз-ресемплер */
extern void func_0062BD64(ppu_context*) __attribute__((weak)); /* его caller */
extern void func_005133A0(ppu_context*) __attribute__((weak)); /* фид-ветка */
extern void func_00513908(ppu_context*) __attribute__((weak));
extern void func_0053FA10(ppu_context*) __attribute__((weak)); /* 10× в теле */
extern void func_00517850(ppu_context*) __attribute__((weak));
extern void func_00516440(ppu_context*) __attribute__((weak));

static const struct { uint64_t addr; func_t fn; const char* name; } known[] = {
    { 0x0062A8E0ULL, func_0062A8E0, "func_0062A8E0 (resampler)" },
    { 0x0062BD64ULL, func_0062BD64, "func_0062BD64 (caller)" },
    { 0x005133A0ULL, func_005133A0, "func_005133A0 (feed)" },
    { 0x00513908ULL, func_00513908, "func_00513908" },
    { 0x0053FA10ULL, func_0053FA10, "func_0053FA10" },
    { 0x00517850ULL, func_00517850, "func_00517850" },
    { 0x00516440ULL, func_00516440, "func_00516440" },
};

static func_t resolve(uint64_t addr)
{
    for (size_t i = 0; i < sizeof known / sizeof known[0]; i++) {
        if (known[i].addr == addr) {
            if (!known[i].fn) fprintf(stderr, "[harness] %s есть в таблице харнесса, но не слинкован\n", known[i].name);
            return known[i].fn;
        }
    }
    /* fallback: полная function_table generated-C, если чанк с ней слинкован
     * (сами externы объявлены на уровне файла — weak в C++ локально не работает) */
    if (function_table && function_table_count) {
        for (uint64_t i = 0; i < function_table_count; i++) {
            if (function_table[i].addr == addr) return function_table[i].func;
        }
    }
    return NULL;
}

static void dump_ctx(const char* tag)
{
    printf("[%s] fpr0=%.9g fpr1=%.9g fpr2=%.9g fpr13=%.9g cr=0x%08x lr=0x%llx\n",
           tag, g_ctx.fpr[0], g_ctx.fpr[1], g_ctx.fpr[2], g_ctx.fpr[13],
           g_ctx.cr, (unsigned long long)g_ctx.lr);
    printf("[%s] r3=0x%llx r4=0x%llx r5=0x%llx r6=0x%llx r7=0x%llx r8=0x%llx r9=0x%llx r10=0x%llx\n",
           tag, (unsigned long long)g_ctx.gpr[3], (unsigned long long)g_ctx.gpr[4],
           (unsigned long long)g_ctx.gpr[5], (unsigned long long)g_ctx.gpr[6],
           (unsigned long long)g_ctx.gpr[7], (unsigned long long)g_ctx.gpr[8],
           (unsigned long long)g_ctx.gpr[9], (unsigned long long)g_ctx.gpr[10]);
}

int main(int argc, char** argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: harness abi <func-addr-hex>\n"
                        "       harness call <func-addr-hex> [r3] [r4] [r5] [r6] [iters]\n"
                        "       harness ref94 <func-addr-hex> [num] [den] [out-rate]\n"
                        "       harness image <path> <vaddr-hex>\n");
        return 2;
    }
    const char* mode = argv[1];
    if (!strcmp(mode, "image") && argc >= 4) {
        return harness_load_image(argv[2], strtoull(argv[3], NULL, 16)) ? 1 : 0;
    }
    if (argc < 3) return 2;
    uint64_t faddr = strtoull(argv[2], NULL, 16);
    func_t fn = resolve(faddr);
    if (!fn) { fprintf(stderr, "[harness] func 0x%llx нет в function_table\n", (unsigned long long)faddr); return 3; }

    ctx_init();

    if (!strcmp(mode, "abi")) {
        ctx_abi_marks();
        /* Чистые нули в shadow-VM под маркерными окнами: функция увидит
         * валидные (но пустые) структуры. */
        fn(&g_ctx);
        dump_ctx("abi");
        return 0;
    }
    if (!strcmp(mode, "call")) {
        ctx_abi_marks();
        if (argc > 3) g_ctx.gpr[3] = strtoull(argv[3], NULL, 0);
        if (argc > 4) g_ctx.gpr[4] = strtoull(argv[4], NULL, 0);
        if (argc > 5) g_ctx.gpr[5] = strtoull(argv[5], NULL, 0);
        if (argc > 6) g_ctx.gpr[6] = strtoull(argv[6], NULL, 0);
        int iters = argc > 7 ? atoi(argv[7]) : 1;
        for (int i = 0; i < iters; i++) {
            g_ctx.fpr[0] = 0; g_ctx.fpr[1] = 1.0; /* seed аккумулятора */
            fn(&g_ctx);
            printf("iter %d fpr0=%.9g fpr1=%.9g r3=0x%llx\n", i,
                   g_ctx.fpr[0], g_ctx.fpr[1], (unsigned long long)g_ctx.gpr[3]);
        }
        dump_ctx("call");
        printf("[call] mem[r3]=%08x mem[r4]=%08x\n", vm_read32(g_ctx.gpr[3]), vm_read32(g_ctx.gpr[4]));
        return 0;
    }
    if (!strcmp(mode, "ref94")) {
        /* Синтез эталона зззз (94 Гц при номинале ~[nf]: числитель/знаменатель
         * из аргументов; выход — текстовая таблица отсчётов по кривой фейда). */
        double num = argc > 3 ? atof(argv[3]) : 1.0;
        double den = argc > 4 ? atof(argv[4]) : 1.0;
        int n = argc > 5 ? atoi(argv[5]) : 32;
        for (int i = 0; i < n; i++) {
            double x = num / den;                 /* шаг фейда */
            printf("ref94 %3d prev=0 next=x/2=%.9g next=x=%.9g\n", i, x / 2.0, x);
        }
        return 0;
    }
    if (!strcmp(mode, "full") && argc >= 3) {
        /* Эксперимент ф17t-v2: полный сид r26-структуры по чтению тела
         * 62A8E0 (mode=1 -> циклы A (PCM int16->float x gain) и B (interp)). */
        uint64_t base = 0x30000000;      /* r26 */
        uint64_t pcm  = 0x30100000;      /* [r26+8]  — int16 PCM вход */
        uint64_t toc  = 0x20000000;      /* r2 (TOC) */
        g_ctx.gpr[26] = base;
        g_ctx.gpr[25] = base + 0x100;
        g_ctx.gpr[14] = base + 0x2000;   /* r11 = r14 + 0x6480 в другой ветке */
        g_ctx.gpr[15] = base + 0x3000;   /* r6 = r15 — база таблицы сэмплов loop B */
        /* r26-структура: +4=0 (EQ с r19=0), +8=PCM ptr, +0xC=mode 1,
         * +0x10=count, +0x14=loop-B count, +0x1C=frac, +0x20=step */
        vm_write32(base + 0x4, 0);
        vm_write32(base + 0x8, (uint32_t)pcm);
        vm_write32(base + 0xC, 1);
        vm_write32(base + 0x10, 16);
        vm_write32(base + 0x14, 8);
        vm_write32(base + 0x1C, 0x200);
        vm_write32(base + 0x20, 0x400);
        /* ф17u КЛЮЧ: тело 62A8E0 грузит базу состояния ИЗ TOC-СЛОТА
         * [r2-0x7D00] (строка 73 тела) — сид r26 как GPR затирается.
         * Сеем глобальный указатель состояния в слот TOC. */
        vm_write32(toc - 0x7D00ULL, (uint32_t)base);
        /* PCM: int16 BE рампа 1000..16000 */
        for (int i = 0; i < 16; i++) {
            int16_t s = (int16_t)(1000 * (i + 1));
            uint16_t be = __builtin_bswap16((uint16_t)s);
            vm_write16(pcm + (uint64_t)(i * 2), be);
        }
        /* TOC-константы: gain (fpr25) и прочие float'ы */
        { float g = 0.5f; uint32_t b; memcpy(&b, &g, 4); vm_write32(toc - 0x7CE8ULL, b); }
        float one = 1.0f; uint32_t ob; memcpy(&ob, &one, 4);
        vm_write32(toc - 0x7CA8ULL, ob); vm_write32(toc - 0x7CA4ULL, ob);
        vm_write32(toc - 0x7C9CULL, ob); vm_write32(toc - 0x7C88ULL, ob);
        fn(&g_ctx);
        /* Дамп: выход loop A (float по base+0x4884) и состояние структуры */
        printf("[full] outA floats:");
        for (int i = 0; i < 16; i++) {
            uint32_t b = vm_read32(base + 0x4884 + (uint64_t)(i * 4)); float f; memcpy(&f, &b, 4);
            printf(" %.3f", f);
        }
        printf("\n[full] state after: +4=%u +8=%08x +C=%u +10=%u +14=%u +1C=%u +20=%u\n",
               vm_read32(base + 0x4), vm_read32(base + 0x8), vm_read32(base + 0xC),
               vm_read32(base + 0x10), vm_read32(base + 0x14), vm_read32(base + 0x1C),
               vm_read32(base + 0x20));
        dump_ctx("full");
        return 0;
    }
    if (!strcmp(mode, "fade") && argc >= 2) {
        /* ф17u fade-эксперимент: 8 callback'ов 62A8E0 с реальной раскладкой
         * (r26=[TOC-0x7D00], голосовые записи r30+0x20000+0x6C64, r30=[TOC-0x7C4C],
         * r24=[TOC-0x7C80]) и фейд-тройками [0, x/2, x] (ф18). Цель: увидеть,
         * как рендерер B538 ведёт фейд — плавно (0→полный за 8 кадров) или
         * зззз-рестартами. */
        uint64_t base = 0x30000000;      /* r26 = [TOC-0x7D00] */
        uint64_t vbase = 0x31000000;     /* r30 = [TOC-0x7C4C] */
        uint64_t pbase = 0x32000000;     /* r24 = [TOC-0x7C80] */
        uint64_t toc  = 0x20000000;
        float one = 1.0f, half = 0.5f, zero = 0.0f;
        uint32_t ob, hb, zb; memcpy(&ob, &one, 4); memcpy(&hb, &half, 4); memcpy(&zb, &zero, 4);
        vm_write32(toc - 0x7D00ULL, (uint32_t)base);
        vm_write32(toc - 0x7C4CULL, (uint32_t)vbase);
        vm_write32(toc - 0x7C80ULL, (uint32_t)pbase);
        vm_write32(toc - 0x7CF0ULL, ob);  /* fpr4 */
        vm_write32(toc - 0x7C84ULL, hb);  /* fpr5 */
        vm_write32(toc - 0x7CE8ULL, hb);  /* gain (fpr25 из [TOC-0x7CE8]) */
        vm_write32(toc - 0x7CBCULL, ob);  /* fpr8 */
        vm_write32(toc - 0x7CA8ULL, ob);  vm_write32(toc - 0x7CA4ULL, ob);
        vm_write32(toc - 0x7C9CULL, ob);  vm_write32(toc - 0x7C88ULL, ob);
        vm_write32(base + 0x4, 1);        /* N=1: cr-bit1=EQ/bit2=GT: GT -> вход в канал-луп */
        vm_write32(base + 0xC, 2);        /* ch0+0x4 mode=2: инлайн PCM + выход в B4DC/B538 */
        vm_write32(base + 0x1C0C, 1000);  /* countdown > 0: ветка !GT уходит в BC10 при 0 */
        /* Голосовые записи A: vbase+0x20000+0x6C64 + i*0x18:
         * +0x0 prev, +0x4 current, +0x8 target, +0x14 счётчик. */
        /* Коэффициентная/аккумуляторная область vbase+0x20000..+0x30000:
         * паттерн 0.25 — любое изменение = цикл писал. */
        { float q = 0.25f; uint32_t qb; memcpy(&qb, &q, 4);
          for (uint64_t a = 0; a < 0x10000; a += 4) vm_write32(vbase + 0x20000ULL + a, qb); }
        for (int i = 0; i < 8; i++) {
            uint64_t rec = vbase + 0x20000ULL + 0x6C64ULL + (uint64_t)i * 0x18;
            vm_write32(rec + 0x0, hb);   /* prev = 0.5 */
            vm_write32(rec + 0x4, hb);   /* current = 0.5 */
            vm_write32(rec + 0x8, ob);   /* target = 1.0 */
            vm_write32(rec + 0x14, 3);   /* счётчик шага: mid-fade — движение видно */
        }
        /* Позиция голоса: [r24+0] = АБСОЛЮТНЫЙ адрес слова "длина фейда".
         * Строки 894-915 тела: gpr[0]=[r24+0]; gpr[8]=gpr[5]+gpr[0];
         * cmp([gpr[8]+0], счётчик); НЕ EQ -> vm_write32(rec+0x14, 0) —
         * СБРОС счётчика фейда. При длине 0 (порт-дивергенция) фейд
         * рестартует каждый кадр = зззз. */
        int fade_len = argc > 3 ? atoi(argv[3]) : 8;
        vm_write32(pbase + 0x20, fade_len);               /* длина фейда (второй луп, line 926) */
        vm_write32(pbase, (uint32_t)(pbase + 0x40));      /* первый луп: [pbase+0] = адрес слова длины */
        vm_write32(pbase + 0x40, fade_len);
        for (int it = 0; it < 10; it++) {
            g_ctx.gpr[26] = base;
            fn(&g_ctx);
            printf("[fade] it=%d out4880:", it);
            for (int i = 0; i < 4; i++) {
                uint32_t b = vm_read32(base + 0x4880 + (uint64_t)(i * 4)); float f; memcpy(&f, &b, 4);
                printf(" %.5f", f);
            }
            uint32_t r0 = vm_read32(vbase + 0x20000ULL + 0x6C64ULL);
            uint32_t t8 = vm_read32(vbase + 0x20000ULL + 0x6C64ULL + 0x8);
            uint32_t cf = vm_read32(vbase + 0x20000ULL + 0x8000ULL);
            float fr, ft8, fcf; memcpy(&fr, &r0, 4); memcpy(&ft8, &t8, 4); memcpy(&fcf, &cf, 4);
            float fa; { uint32_t ab = vm_read32(base + 0x4884); memcpy(&fa, &ab, 4); }
            printf(" | r3=%08llx rec0 prev=%.5f faded=%.5f ctr=%u coeff=%.5f outA0=%.5f\n",
                   (unsigned long long)g_ctx.gpr[3], fr, ft8,
                   vm_read32(vbase + 0x20000ULL + 0x6C64ULL + 0x14), fcf, fa);
        }
        return 0;
    }
    if (!strcmp(mode, "chans") && argc >= 7) {
        /* Эксперимент ф17t: r26 = база состояния аудио-подсистемы (4 канала по
         * +0x6250/0x6A50/0x7250/0x7A50, float на +0 — механизм из тела 62A8E0);
         * r28/r29/r9 — прочие указатели состояния из ABI-зондов ф17s. Сеем
         * nf-значения (BUGS ф18: 331.05/348.97/341.24/458.51 Гц) и смотрим,
         * степает ли функция канальные float'ы. */
        uint64_t r26 = strtoull(argv[3], NULL, 16);
        uint64_t r28 = strtoull(argv[4], NULL, 16);
        uint64_t r29 = strtoull(argv[5], NULL, 16);
        uint64_t r9  = strtoull(argv[6], NULL, 16);
        static const double nf[4] = { 331.05, 348.97, 341.24, 458.51 };
        static const uint64_t ch_off[4] = { 0x6250, 0x6A50, 0x7250, 0x7A50 };
        g_ctx.gpr[26] = r26; g_ctx.gpr[28] = r28; g_ctx.gpr[29] = r29; g_ctx.gpr[9] = r9;
        g_ctx.gpr[25] = r26 + 0x100;   /* частый компаньон r26 в теле */
        for (int c = 0; c < 4; c++) {
            float f = (float)nf[c]; uint32_t bits; memcpy(&bits, &f, 4);
            vm_write32(r26 + ch_off[c], bits);
        }
        if (argc > 7) vm_write32(r28 + 0xC, (uint32_t)strtoull(argv[7], NULL, 0));
        if (argc > 8) vm_write32(r9 + 0x0, (uint32_t)strtoull(argv[8], NULL, 0));
        printf("[chans] before:");
        for (int c = 0; c < 4; c++) {
            uint32_t bits = vm_read32(r26 + ch_off[c]); float f; memcpy(&f, &bits, 4);
            printf(" ch%d=%.4f", c, f);
        }
        printf("\n");
        fn(&g_ctx);
        printf("[chans] after:");
        for (int c = 0; c < 4; c++) {
            uint32_t bits = vm_read32(r26 + ch_off[c]); float f; memcpy(&f, &bits, 4);
            printf(" ch%d=%.4f", c, f);
        }
        printf("\n");
        dump_ctx("chans");
        return 0;
    }
    if (!strcmp(mode, "replay") && argc >= 4) {
        /* Реплей снятого из host-run состояния (probe v6): сеем captured
         * слова в shadow-VM по тем же адресам, запускаем функцию, печатаем
         * before/after всех секций + выход. Формат файла:
         *   r26=<hex> r28=<hex> r29=<hex> r2=<hex>
         *   sec26=<8 слов> | sec1c00=<4> | toc=<8> | sec28a50=<8> | ch<N>=<28>
         */
        FILE* sf = fopen(argv[3], "r");
        if (!sf) { fprintf(stderr, "[harness] нет файла состояния %s\n", argv[3]); return 4; }
        uint64_t s26 = 0, s28 = 0, s29 = 0, s2 = 0;
        uint64_t vbase = 0, pbase = 0;   /* v8: голосовые записи / p24 */
        char line[2048];
        while (fgets(line, sizeof line, sf)) {
            char* nl = strchr(line, '\n'); if (nl) *nl = 0;
            if (!strncmp(line, "r26=", 4)) {
                sscanf(line, "r26=%llx r28=%llx r29=%llx r2=%llx",
                       (unsigned long long*)&s26, (unsigned long long*)&s28,
                       (unsigned long long*)&s29, (unsigned long long*)&s2);
            } else if (!strncmp(line, "sec26=", 6)) {
                uint32_t w[8]; int n = 0; char* t = strtok(line + 6, " ");
                while (t && n < 8) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(s26 + 4 * i, w[i]);
            } else if (!strncmp(line, "sec1c00=", 8)) {
                uint32_t w[4]; int n = 0; char* t = strtok(line + 8, " ");
                while (t && n < 4) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(s26 + 0x1C00 + 4 * i, w[i]);
            } else if (!strncmp(line, "toc=", 4)) {
                static const uint64_t off[8] = { 0x7CF0, 0x7CE8, 0x7CAC, 0x7CA8, 0x7CA4, 0x7C9C, 0x7C98, 0x7C90 };
                uint32_t w[8]; int n = 0; char* t = strtok(line + 4, " ");
                while (t && n < 8) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(s2 - off[i], w[i]);
            } else if (!strncmp(line, "sec28a50=", 9)) {
                uint32_t w[8]; int n = 0; char* t = strtok(line + 9, " ");
                while (t && n < 8) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(s26 + 0x28A50 + 4 * i, w[i]);
            } else if (!strncmp(line, "sec5a50=", 8)) {
                /* ф17u3: коэффициенты loop B lerp (r26+0x5A50+i*4) */
                uint32_t w[4]; int n = 0; char* t = strtok(line + 8, " ");
                while (t && n < 4) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(s26 + 0x5A50 + 4 * i, w[i]);
            } else if (!strncmp(line, "gtoc=", 5)) {
                /* ф17u3: v8 gtoc-слоты [-0x7D00,-0x7D04,-0x7CB0,-0x7CBC,
                 * -0x7C4C,-0x7C50,-0x7C40,-0x7C80] — база состояния, голосовые
                 * записи и p24 среди них */
                static const uint64_t goff[8] = { 0x7D00, 0x7D04, 0x7CB0, 0x7CBC, 0x7C4C, 0x7C50, 0x7C40, 0x7C80 };
                uint32_t w[8]; int n = 0; char* t = strtok(line + 5, " ");
                while (t && n < 8) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(s2 - goff[i], w[i]);
            } else if (!strncmp(line, "vbase=", 6)) {
                vbase = strtoull(line + 6, NULL, 16);
            } else if (!strncmp(line, "pb=", 3)) {
                pbase = strtoull(line + 3, NULL, 16);
            } else if (!strncmp(line, "vr", 2) && vbase) {
                /* голосовая запись k (6 слов) на vbase+0x20000+0x6C64+k*0x18 */
                int k = atoi(line + 2);
                uint32_t w[6]; int n = 0; char* eq = strchr(line, '=');
                if (eq) { char* t = strtok(eq + 1, " ");
                    while (t && n < 6) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); } }
                uint64_t rec = vbase + 0x20000ULL + 0x6C64ULL + (uint64_t)k * 0x18;
                for (int i = 0; i < n; i++) vm_write32(rec + 4 * i, w[i]);
            } else if (!strncmp(line, "acc8000=", 8) && vbase) {
                uint32_t w[4]; int n = 0; char* t = strtok(line + 8, " ");
                while (t && n < 4) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(vbase + 0x20000ULL + 0x8000ULL + 4 * i, w[i]);
            } else if (!strncmp(line, "p24=", 4) && pbase) {
                static const uint64_t poff[4] = { 0x0, 0x20, 0x40, 0x44 };
                uint32_t w[4]; int n = 0; char* t = strtok(line + 4, " ");
                while (t && n < 4) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); }
                for (int i = 0; i < n; i++) vm_write32(pbase + poff[i], w[i]);
            } else if (!strncmp(line, "ch", 2)) {
                int k = atoi(line + 2);
                uint32_t w[28]; int n = 0; char* eq = strchr(line, '=');
                if (eq) { char* t = strtok(eq + 1, " ");
                    while (t && n < 28) { w[n++] = (uint32_t)strtoul(t, NULL, 16); t = strtok(NULL, " "); } }
                for (int i = 0; i < n; i++) vm_write32(s26 + 8 + (uint64_t)k * 0x70 + 4 * i, w[i]);
            }
        }
        fclose(sf);
        if (!s26 || !s2) { fprintf(stderr, "[harness] в файле нет r26=/r2= строки\n"); return 4; }
        g_ctx.gpr[26] = s26; g_ctx.gpr[28] = s28; g_ctx.gpr[29] = s29; g_ctx.gpr[2] = s2;
        printf("[replay] state: r26=%08llx r28=%08llx r29=%08llx r2=%08llx\n",
               (unsigned long long)s26, (unsigned long long)s28,
               (unsigned long long)s29, (unsigned long long)s2);
        fn(&g_ctx);
        printf("[replay] after sec26:");
        for (int i = 0; i < 8; i++) printf(" %08x", vm_read32(s26 + 4 * i));
        printf("\n[replay] after sec1c00:");
        for (int i = 0; i < 4; i++) printf(" %08x", vm_read32(s26 + 0x1C00 + 4 * i));
        printf("\n[replay] after ch0:");
        for (int i = 0; i < 28; i++) printf(" %08x", vm_read32(s26 + 8 + 4 * i));
        printf("\n[replay] after out4880:");
        for (int i = 0; i < 8; i++) printf(" %08x", vm_read32(s26 + 0x4880 + 4 * i));
        printf("\n");
        dump_ctx("replay");
        return 0;
    }
    if (!strcmp(mode, "peek") && argc >= 4) {
        uint64_t a = strtoull(argv[3], NULL, 16);
        printf("peek 0x%llx = %08x\n", (unsigned long long)a, vm_read32(a));
        return 0;
    }
    fprintf(stderr, "неизвестный режим: %s\n", mode);
    return 2;
}
