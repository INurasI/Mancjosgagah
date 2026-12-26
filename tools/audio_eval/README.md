# Audio boundary evaluation (reproducible)

Input: raw interleaved stereo float32, 48 kHz. Captures from the user's `Uu.zip`
(`audio_capture_mix.raw`, `audio_capture_port0.raw`) unpacked to `build/scratch/uu/`.

## B-022i: repair test and capture run (repo root)

    gcc -std=gnu11 -O1 -Wall -Wextra -Iandroid/overlays tools/audio_eval/test_audio_boundary.c -o build/scratch/test_boundary -lm
    build/scratch/test_boundary                       # must print ALL PASS, exit 0
    gcc -std=gnu11 -O1 -Wall -Wextra -Iandroid/overlays tools/audio_eval/run_boundary.c -o build/scratch/run_boundary -lm
    build/scratch/run_boundary build/scratch/uu/audio_capture_mix.raw build/scratch/bnd_final.raw
    /tmp/venv/bin/python tools/audio_eval/join_metric.py build/scratch/uu/audio_capture_mix.raw build/scratch/bnd_final.raw

join_metric: broken join = step > 2 x max(in-block step of the two neighbours) (same as the repair trigger).

## PDG3 stretch experiment (rejected)

    gcc -std=gnu11 -O1 -Wall -Ithird_party/pdg3-audio/ps3recomp/libs/audio tools/audio_eval/run_stretch.c -o build/scratch/run_stretch -lm
    build/scratch/run_stretch build/scratch/uu/audio_capture_mix.raw out_pass.raw 0     # queue full
    build/scratch/run_stretch build/scratch/uu/audio_capture_mix.raw out_stretch.raw 1   # queue empty (0.88x)
    /tmp/venv/bin/python tools/audio_eval/boundary_metric.py out_pass.raw out_stretch.raw
    /tmp/venv/bin/python tools/audio_eval/gridfree_clicks.py build/scratch/uu/audio_capture_mix.raw out_stretch.raw

boundary_metric uses the median-based step and is NOT a defect detector (its mid-block control is 12.6 %).
Use join_metric.py for the join verdict.

## Caveat

The capture does not record which build produced it, so "variant=none" is not established.
The mix is not reproducible from port 0 alone (correlation 0.09): other ports contribute, and their data is not in the archive.
