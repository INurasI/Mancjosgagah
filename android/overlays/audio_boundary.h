/*
 * audio_boundary.h -- B-022i: repair of 256-sample block boundaries in the mixed output.
 *
 * Problem ("zzzz" in the user's reports): the mix emits one 256-frame block per
 * period. When the first sample of a block jumps far from the last sample of the
 * previous block, the join is heard as a 187.5 Hz buzz. A join is "broken" when
 * its step is more than 2x the natural step of the two adjacent blocks.
 *
 * Repair: a causal raised-cosine crossfade over the first K samples of the block,
 * from the previous block's last output sample into the block's own samples.
 * Applied only to broken joins, and only when the join gets measurably better
 * (energy across the join window falls, the largest join step does not grow
 * beyond max(original join, 2 * natural)). Clean audio is left bit-identical.
 *
 * Causal: uses only samples already emitted plus the current block; no lookahead.
 * Stereo interleaved float buffer, frames = 256 per call, state per channel.
 */
#ifndef PS3RECOMP_AUDIO_BOUNDARY_H
#define PS3RECOMP_AUDIO_BOUNDARY_H

#include <math.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define AUDIO_BOUNDARY_K 16

typedef struct {
    float prev_last[2];   /* last emitted sample of the previous block, per channel */
    float prev_nat[2];    /* natural step measured inside the previous block (s >= 2) */
    int   initialized;
    unsigned long long repaired_joins;   /* diagnostics */
} AudioBoundaryState;

static inline void audio_boundary_reset(AudioBoundaryState* st)
{
    if (st) memset(st, 0, sizeof *st);
}

/* Repairs one block in place. `buf` holds `frames` stereo frames (interleaved L,R). */
static inline void audio_boundary_process(AudioBoundaryState* st, float* buf, unsigned frames)
{
    if (!st || !buf || frames < (unsigned)AUDIO_BOUNDARY_K + 2u) return;

    for (int ch = 0; ch < 2; ch++) {
        float* x = buf + ch;                       /* x[s*2] is sample s of this channel */

        /* natural step of this block: max |x[s]-x[s-1]| for s >= 2 (step 0->1 excluded:
         * sample 0 may be a corrupt sample, which would inflate the natural step) */
        float nat_this = 0.0f;
        for (unsigned s = 2; s < frames; s++) {
            const float d = fabsf(x[s * 2u] - x[(s - 1u) * 2u]);
            if (d > nat_this) nat_this = d;
        }

        if (st->initialized) {
            const float prev = st->prev_last[ch];
            const float bstep = fabsf(x[0] - prev);
            const float nat = nat_this > st->prev_nat[ch] ? nat_this : st->prev_nat[ch];

            if (nat > 0.0f && bstep > 2.0f * nat) {
                float cand[AUDIO_BOUNDARY_K];
                float e_orig = 0.0f, e_new = 0.0f;
                float join_orig = bstep, join_new = 0.0f;
                float p_orig = prev, p_new = prev;

                for (int s = 0; s < AUDIO_BOUNDARY_K; s++) {
                    const float w = 0.5f * (1.0f - cosf((float)M_PI * (float)(s + 1) / (float)(AUDIO_BOUNDARY_K + 1)));
                    cand[s] = prev * (1.0f - w) + x[(unsigned)s * 2u] * w;

                    const float d_o = x[(unsigned)s * 2u] - p_orig;
                    const float d_n = cand[s] - p_new;
                    e_orig += d_o * d_o;
                    e_new  += d_n * d_n;
                    if (fabsf(d_n) > join_new) join_new = fabsf(d_n);
                    p_orig = x[(unsigned)s * 2u];
                    p_new = cand[s];
                }

                const float limit = join_orig > 2.0f * nat ? join_orig : 2.0f * nat;
                if (e_new < e_orig && join_new <= limit) {
                    for (int s = 0; s < AUDIO_BOUNDARY_K; s++) x[(unsigned)s * 2u] = cand[s];
                    st->repaired_joins++;
                }
            }
        }

        st->prev_nat[ch] = nat_this;
        st->prev_last[ch] = x[(frames - 1u) * 2u];
    }
    st->initialized = 1;
}

#endif /* PS3RECOMP_AUDIO_BOUNDARY_H */
