/* usage: run_boundary in.raw out.raw
 * in/out: interleaved stereo float32, 48 kHz. Processes 256-frame blocks in order
 * with the shipped audio_boundary.h, exactly as the mix thread does per period. */
#include <stdio.h>
#include <stdlib.h>
#include "audio_boundary.h"

int main(int argc, char** argv)
{
    if (argc < 3) return 2;
    FILE* f = fopen(argv[1], "rb");
    if (!f) return 3;
    fseek(f, 0, SEEK_END);
    long n = ftell(f) / (long)sizeof(float);
    rewind(f);
    float* buf = malloc((size_t)n * sizeof(float));
    if (!buf || fread(buf, sizeof(float), (size_t)n, f) != (size_t)n) return 4;
    fclose(f);

    AudioBoundaryState st;
    audio_boundary_reset(&st);
    const long frames = n / 2;
    const unsigned B = 256;
    for (long p = 0; p + (long)B <= frames; p += B)
        audio_boundary_process(&st, buf + p * 2, B);

    FILE* o = fopen(argv[2], "wb");
    if (!o) return 5;
    fwrite(buf, sizeof(float), (size_t)n, o);
    fclose(o);
    printf("frames=%ld repaired_joins=%llu\n", frames, st.repaired_joins);
    free(buf);
    return 0;
}
