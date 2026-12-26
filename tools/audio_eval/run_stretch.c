#include <stdio.h>
#include <stdlib.h>
#include "audio_stretch.h"
/* usage: run_stretch in.raw out.raw mode   mode: 0 = queue full (passthrough), 1 = queue empty (stretch) */
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    long n = ftell(f) / (long)sizeof(float);
    rewind(f);
    float *in = malloc((size_t)n * sizeof(float));
    if (fread(in, sizeof(float), (size_t)n, f) != (size_t)n) return 3;
    fclose(f);
    int mode = atoi(argv[3]);
    AudioStretchState st;
    audio_stretch_reset(&st);
    float *out = malloc(sizeof(float) * 256 * 2 * 4);
    FILE *o = fopen(argv[2], "wb");
    if (!o) return 4;
    long frames = n / 2;
    uint32_t B = 256;
    long total = 0;
    for (long p = 0; p < frames; p += B) {
        uint32_t bf = (frames - p < (long)B) ? (uint32_t)(frames - p) : B;
        uint32_t q = mode ? 0u : 4096u;
        uint32_t w = B * 2u;
        uint32_t k = audio_stretch_process(&st, in + p * 2, bf, q, w, out, B * 2u * 2u);
        fwrite(out, sizeof(float), (size_t)k * 2, o);
        total += k;
    }
    fclose(o);
    printf("in_frames=%ld out_frames=%ld\n", frames, total);
    return 0;
}
