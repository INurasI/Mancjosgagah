# Audio boundary evaluation (reproducible)

Input format: raw interleaved stereo float32 at 48 kHz (verified on the user's
`audio_capture_mix.raw`: L/R correlation 0.993, peak 0.4475, no wrap-around;
s16 interpretation gives |step| > 1 and is rejected).

Reproduce (from repo root, with the captures unpacked to build/scratch/uu/):

    /tmp/venv/bin/python tools/audio_eval/boundary_metric.py build/scratch/uu/audio_capture_mix.raw
    gcc -std=gnu11 -O1 -Wall -Ithird_party/pdg3-audio/ps3recomp/libs/audio \
        tools/audio_eval/run_stretch.c -o build/scratch/run_stretch -lm
    build/scratch/run_stretch build/scratch/uu/audio_capture_mix.raw out_pass.raw 0   # queue full
    build/scratch/run_stretch build/scratch/uu/audio_capture_mix.raw out_stretch.raw 1 # queue empty
    /tmp/venv/bin/python tools/audio_eval/boundary_metric.py out_pass.raw out_stretch.raw
    /tmp/venv/bin/python tools/audio_eval/gridfree_clicks.py build/scratch/uu/audio_capture_mix.raw out_stretch.raw

Metrics:
- boundary_metric: broken = step at a 256-block boundary > 2x max(natural step of the two blocks).
  control = same ratio measured mid-block.
- gridfree_clicks: no block grid assumed; click = jump > 10x global median jump and > 0.5x RMS.

Caveat: the variant that produced `audio_capture_mix.raw` is not recorded in the capture.
Do not call it "variant=none" without confirming that.
