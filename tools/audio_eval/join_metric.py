"""Join metric that matches the repair trigger (B-022i).

For each 256-frame block boundary k (k>=1) on the left channel:
  bstep = |x[kB] - x[kB-1]|
  nat   = max(max_step_in_block(k-1), max_step_in_block(k))   (steps s>=2 inside each block)
broken = bstep > 2 * nat
Also reports the join energy e = sum of squared steps over the 16 samples after the join,
and the per-file count of broken joins. Usage: join_metric.py file [file...]
"""
import sys
import numpy as np

B = 256


def block_nat(x, k):
    seg = x[k * B:(k + 1) * B]
    d = np.abs(np.diff(seg))           # d[i] = |seg[i+1]-seg[i]|
    return float(np.max(d[1:])) if len(d) > 1 else 0.0   # steps s>=2 (drop the 0->1 step)


def analyse(x):
    nb = len(x) // B
    nat = [block_nat(x, k) for k in range(nb)]
    broken = 0
    energy = 0.0
    worst = 0.0
    for k in range(1, nb):
        b = k * B
        bstep = abs(x[b] - x[b - 1])
        n = max(nat[k - 1], nat[k], 1e-12)
        r = bstep / n
        worst = max(worst, r)
        if bstep > 2 * n:
            broken += 1
        seg = x[b - 1:b + 16]
        energy += float(np.sum(np.diff(seg) ** 2))
    return nb - 1, broken, worst, energy


def main():
    for path in sys.argv[1:]:
        a = np.fromfile(path, dtype=np.float32).astype(np.float64)
        x = a[0::2]
        n, broken, worst, energy = analyse(x)
        print(f"{path}: joins={n} broken={broken} ({100.0*broken/max(n,1):.2f}%) "
              f"worst_ratio={worst:.2f} join_energy={energy:.6f}")


if __name__ == "__main__":
    main()
