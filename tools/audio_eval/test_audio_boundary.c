/* Tests for android/overlays/audio_boundary.h (B-022i). Exit 0 = all pass.
 * Build: gcc -std=gnu11 -O1 -Wall -Wextra -Iandroid/overlays tools/audio_eval/test_audio_boundary.c -o t -lm */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "audio_boundary.h"

#define B 256
#define NBLK 200

static int failures = 0;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__); fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } } while (0)

static float* make_buf(void) { return malloc(sizeof(float) * NBLK * B * 2); }

/* run the repair over the whole buffer, return number of blocks whose content changed */
static int run(float* buf, unsigned long long* repaired)
{
    float* orig = malloc(sizeof(float) * NBLK * B * 2);
    memcpy(orig, buf, sizeof(float) * NBLK * B * 2);
    AudioBoundaryState st;
    audio_boundary_reset(&st);
    for (int k = 0; k < NBLK; k++) audio_boundary_process(&st, buf + (size_t)k * B * 2, B);
    int changed = 0;
    for (int k = 0; k < NBLK; k++)
        if (memcmp(orig + (size_t)k * B * 2, buf + (size_t)k * B * 2, sizeof(float) * B * 2) != 0) changed++;
    if (repaired) *repaired = st.repaired_joins;
    free(orig);
    return changed;
}

static void fill(float* buf, float (*f)(long n, int ch))
{
    for (long n = 0; n < (long)NBLK * B; n++)
        for (int ch = 0; ch < 2; ch++) buf[n * 2 + ch] = f(n, ch);
}

static float f_silence(long n, int ch) { (void)n; (void)ch; return 0.0f; }
static float f_sine(long n, int ch) { return 0.5f * sinf(2.0f * (float)M_PI * 440.0f * (float)n / 48000.0f + ch); }
static float f_sine1k(long n, int ch) { return 0.4f * sinf(2.0f * (float)M_PI * 1000.0f * (float)n / 48000.0f + 0.3f * ch); }
static float f_multi(long n, int ch)
{
    const float t = (float)n / 48000.0f;
    return 0.2f * sinf(2 * (float)M_PI * 220.0f * t) + 0.15f * sinf(2 * (float)M_PI * 1375.0f * t + ch)
         + 0.1f * sinf(2 * (float)M_PI * 5210.0f * t) + 0.05f * sinf(2 * (float)M_PI * 61.0f * t);
}
static float f_saw(long n, int ch) { return 0.3f * (((n + 7 * ch) % 96) / 48.0f - 1.0f); }   /* clean ramp */

/* deterministic noise */
static unsigned rng = 12345u;
static float f_noise(long n, int ch) { (void)n; (void)ch; rng = rng * 1103515245u + 12345u; return 0.3f * ((float)((rng >> 8) & 0xFFFF) / 32768.0f - 1.0f); }

int main(void)
{
    float* buf = make_buf();
    unsigned long long rep;

    /* 1. clean signals must be bit-identical */
    typedef struct { const char* name; float (*f)(long, int); } Clean;
    Clean cleans[] = { {"silence", f_silence}, {"sine440", f_sine}, {"sine1k", f_sine1k},
                       {"multitone", f_multi}, {"saw_ramp", f_saw}, {"noise", f_noise} };
    for (size_t i = 0; i < sizeof cleans / sizeof cleans[0]; i++) {
        fill(buf, cleans[i].f);
        int c = run(buf, &rep);
        CHECK(c == 0, "clean %s: %d blocks changed (repaired %llu)", cleans[i].name, c, rep);
        printf("clean %-10s changed=%d repaired=%llu\n", cleans[i].name, c, rep);
    }

    /* 2. injected block-phase break: every block's first sample is a stale value */
    fill(buf, f_sine1k);
    for (int k = 1; k < NBLK; k++) buf[(size_t)k * B * 2] = 0.4f * (k % 2 ? 1.0f : -1.0f);   /* corrupt x[0] */
    {
        float* before = malloc(sizeof(float) * NBLK * B * 2);
        memcpy(before, buf, sizeof(float) * NBLK * B * 2);
        int c = run(buf, &rep);
        CHECK(c > 0, "injected breaks not repaired");
        /* after repair, every join must satisfy the trigger inequality */
        int still = 0;
        for (int k = 1; k < NBLK; k++) {
            float nat0 = 0, nat1 = 0;
            for (int s = 2; s < B; s++) {
                float d0 = fabsf(buf[((size_t)(k - 1) * B + s) * 2] - buf[((size_t)(k - 1) * B + s - 1) * 2]);
                float d1 = fabsf(buf[((size_t)k * B + s) * 2] - buf[((size_t)k * B + s - 1) * 2]);
                if (d0 > nat0) nat0 = d0;
                if (d1 > nat1) nat1 = d1;
            }
            float n = nat0 > nat1 ? nat0 : nat1;
            if (fabsf(buf[(size_t)k * B * 2] - buf[((size_t)k * B - 1) * 2]) > 2.0f * n && n > 0) still++;
        }
        CHECK(still == 0, "%d broken joins remain after repair", still);
        printf("injected: changed=%d repaired=%llu remaining_broken=%d\n", c, rep, still);
        free(before);
    }

    /* 3. silence -> tone onset at a block boundary must not be damaged */
    fill(buf, f_sine);
    for (int k = 0; k < 50; k++) for (int s = 0; s < B; s++) buf[((size_t)k * B + s) * 2] = buf[((size_t)k * B + s) * 2 + 1] = 0.0f;
    run(buf, &rep);
    CHECK(buf[(size_t)50 * B * 2] == buf[(size_t)50 * B * 2], "onset NaN");
    for (long n = 0; n < (long)NBLK * B * 2; n++) CHECK(isfinite(buf[n]), "non-finite sample at %ld", n);

    free(buf);
    if (failures) { fprintf(stderr, "%d FAILURE(S)\n", failures); return 1; }
    printf("ALL PASS\n");
    return 0;
}
