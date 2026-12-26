"""Grid-free discontinuity check on the left channel.

For every sample: jump = |x[i+1]-x[i]|. A jump is a 'click' if it exceeds
10x the global median jump AND 0.5x the signal RMS. Reported as click count per
second, plus max jump / RMS. No block grid is assumed, so time-stretched output
is judged on equal terms with the input.
"""
import sys
import numpy as np

RATE = 48000.0

for path in sys.argv[1:]:
    a = np.fromfile(path, dtype=np.float32).astype(np.float64)
    x = a[0::2]
    rms = np.sqrt(np.mean(x * x))
    j = np.abs(np.diff(x))
    med = np.median(j)
    clicks = np.sum((j > 10 * med) & (j > 0.5 * rms))
    secs = len(x) / RATE
    print(f"{path}: frames={len(x)} secs={secs:.2f} rms={rms:.4f} median_jump={med:.5f} "
          f"max_jump/rms={j.max()/rms:.3f} p99.99_jump/rms={np.percentile(j,99.99)/rms:.3f} "
          f"clicks={clicks} ({clicks/secs:.1f}/s)")
