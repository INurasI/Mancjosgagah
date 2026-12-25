/*
 * ps3recomp - Smooth zero-alloc stereo audio time-stretcher for SDL2 queue underrun protection.
 * Gently stretches 256-sample blocks when the SDL queue runs critically low during FPS dips,
 * preventing buffer underrun crackles without adding steady-state latency.
 * Automatically bypassed when low-latency (Final D) mode is active.
 */
#ifndef PS3RECOMP_AUDIO_STRETCH_H
#define PS3RECOMP_AUDIO_STRETCH_H

#include <stdint.h>
#include <string.h>

typedef struct {
    float prev_l;
    float prev_r;
    float ratio;       /* 1.0f = passthrough, <1.0f = stretch (more output samples) */
    int   initialized;
} AudioStretchState;

static inline void audio_stretch_reset(AudioStretchState* st)
{
    if (!st) return;
    memset(st, 0, sizeof *st);
    st->ratio = 1.0f;
}

/*
 * Computes target output frame count for an incoming stereo block of `in_frames`.
 * When `queued_frames` falls below `low_watermark`, smoothly lowers ratio down to ~0.88f
 * (producing up to ~13.6% extra samples) so SDL audio drains gracefully without clicks.
 * Writes stereo float samples into `out` (capacity >= `max_out_frames * 2` floats)
 * and returns the number of stereo frames written.
 */
static inline uint32_t audio_stretch_process(AudioStretchState* st,
                                             const float* in,
                                             uint32_t in_frames,
                                             uint32_t queued_frames,
                                             uint32_t low_watermark,
                                             float* out,
                                             uint32_t max_out_frames)
{
    if (!st || !in || !out || in_frames == 0 || max_out_frames == 0) return 0;
    if (!st->initialized) {
        st->prev_l = in[0];
        st->prev_r = in[1];
        st->ratio = 1.0f;
        st->initialized = 1;
    }

    float target_ratio = 1.0f;
    if (low_watermark > 0 && queued_frames < low_watermark) {
        const float deficit = (float)(low_watermark - queued_frames) / (float)low_watermark;
        target_ratio = 1.0f - 0.12f * deficit; /* down to 0.88x speed (~+13.6% frames) */
        if (target_ratio < 0.88f) target_ratio = 0.88f;
    }
    /* Smooth transition to avoid pitch discontinuities. */
    st->ratio += (target_ratio - st->ratio) * 0.25f;
    if (st->ratio > 0.996f) {
        st->ratio = 1.0f;
        const uint32_t copy_frames = in_frames < max_out_frames ? in_frames : max_out_frames;
        memcpy(out, in, (size_t)copy_frames * 2u * sizeof(float));
        st->prev_l = in[(copy_frames - 1u) * 2u];
        st->prev_r = in[(copy_frames - 1u) * 2u + 1u];
        return copy_frames;
    }

    uint32_t out_frames = (uint32_t)((float)in_frames / st->ratio + 0.5f);
    if (out_frames < in_frames) out_frames = in_frames;
    if (out_frames > max_out_frames) out_frames = max_out_frames;
    if (out_frames == in_frames) {
        memcpy(out, in, (size_t)in_frames * 2u * sizeof(float));
        st->prev_l = in[(in_frames - 1u) * 2u];
        st->prev_r = in[(in_frames - 1u) * 2u + 1u];
        return in_frames;
    }

    /* Map [0..out_frames-1] across [-1..in_frames-1] shifted so sample (out_frames-1) lands
     * cleanly on in[in_frames-1], preserving boundary continuity with st->prev_* and next block. */
    const float span = (float)in_frames / (float)out_frames;
    for (uint32_t i = 0; i < out_frames; i++) {
        const float pos = ((float)i + 1.0f) * span - 1.0f; /* in [-1 + span .. in_frames - 1] */
        float l0, r0, l1, r1, frac;
        if (pos < 0.0f) {
            l0 = st->prev_l; r0 = st->prev_r;
            l1 = in[0];      r1 = in[1];
            frac = pos + 1.0f;
        } else {
            uint32_t idx = (uint32_t)pos;
            if (idx >= in_frames - 1u) {
                idx = in_frames - 1u;
                l0 = l1 = in[idx * 2u];
                r0 = r1 = in[idx * 2u + 1u];
                frac = 0.0f;
            } else {
                frac = pos - (float)idx;
                l0 = in[idx * 2u];       r0 = in[idx * 2u + 1u];
                l1 = in[(idx + 1u) * 2u]; r1 = in[(idx + 1u) * 2u + 1u];
            }
        }
        out[i * 2u]      = l0 + (l1 - l0) * frac;
        out[i * 2u + 1u] = r0 + (r1 - r0) * frac;
    }
    st->prev_l = in[(in_frames - 1u) * 2u];
    st->prev_r = in[(in_frames - 1u) * 2u + 1u];
    return out_frames;
}

#endif /* PS3RECOMP_AUDIO_STRETCH_H */
