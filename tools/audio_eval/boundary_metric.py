"""Boundary-break metric on interleaved stereo float32 (256-frame blocks).

broken boundary: |x[kB]-x[kB-1]| > 2 * max(natural step of block k-1, natural step of block k),
natural step of a block = median |diff| inside that block.
control: same step measured at mid-block positions of the same blocks.
"""
import sys
import numpy as np

B = 256


def metric(x):
    d = np.abs(np.diff(x))
    nb = len(x) // B
    nat = np.array([np.median(d[k * B:(k + 1) * B - 1]) for k in range(nb - 1)])
    bnd, ctrl = [], []
    for k in range(1, len(nat)):
        b = k * B - 1
        n = max(nat[k - 1], nat[k], 1e-9)
        bnd.append(d[b] / n)
        ctrl.append(d[(k - 1) * B + B // 2] / n)
    bnd = np.array(bnd)
    ctrl = np.array(ctrl)
    return {
        "boundaries": len(bnd),
        "broken_pct": 100.0 * np.mean(bnd > 2),
        "ctrl_broken_pct": 100.0 * np.mean(ctrl > 2),
        "max_ratio": float(bnd.max()),
        "p99_ratio": float(np.percentile(bnd, 99)),
    }


def main():
    for path in sys.argv[1:]:
        a = np.fromfile(path, dtype=np.float32).astype(np.float64)
        L = a[0::2]
        r = metric(L)
        print(f"{path}: rms={np.sqrt(np.mean(L*L)):.4f} boundaries={r['boundaries']} "
              f"broken={r['broken_pct']:.2f}% ctrl_broken={r['ctrl_broken_pct']:.2f}% "
              f"max_ratio={r['max_ratio']:.2f} p99={r['p99_ratio']:.2f}")


if __name__ == "__main__":
    main()
