"""Спектральный разбор захвата звука (B-022, r21).

Вход: audio_capture_port0.raw из отчёта устройства (формат r16: на запись
u32 порт + u32 block_idx + 2048 × f32 LE — блоки ПОРТА 0, 48 кГц).

Три теста против гипотез зззз, которые r18 не закрывал:
  A) длинный луп-свип: автокорреляция mix-канала на лагах 50 мс … 2 с
     (r18 проверял только до 88.9 мс — буферный wrap 0.25–1.5 с не был
     замечен; зацикленный фрагмент = «жужжание с плавающей высотой»);
  B) алиасинг-зеркало: если голос декодируется на 22.05/24 кГц и сабмитится
     на 48 кГц БЕЗ ресемплинга, спектр зеркалится вокруг 12 кГц — считаем
     корреляцию полосы [0.5;11] кГц с [13;23.5] кГц (отражённой);
  C) спектральная плоскостность и АМ-огибающая (повтор r18 для контроля).

Использование: python3 tools/capture_spectral.py <port0.raw> [--rate 48000]
Нужен numpy (pip install --break-system-packages numpy).
"""
from __future__ import annotations

import argparse
import struct
import sys

import numpy as np

REC_FMT = struct.Struct('<II')          # порт, block_idx
BLOCK_F32 = 2048                        # сэмплов f32 на канал-запись (порт 0)


def read_port0(path: str):
    """(blocks[N, 2048] f32, [N] block_idx) — только записи порта 0."""
    data = open(path, 'rb').read()
    rec = BLOCK_F32 * 4 + REC_FMT.size
    n = len(data) // rec
    blocks, idxs = [], []
    for i in range(n):
        off = i * rec
        port, idx = REC_FMT.unpack_from(data, off)
        if port != 0:
            continue
        blocks.append(np.frombuffer(data, dtype='<f4', count=BLOCK_F32,
                                    offset=off + REC_FMT.size))
        idxs.append(idx)
    return np.array(blocks, dtype=np.float32), np.array(idxs, dtype=np.int64)


def loop_sweep(x: np.ndarray, rate: int, min_ms=50, max_ms=2000, step_ms=25):
    """Максимальная нормированная корреляция по окнам для каждого лага."""
    mono = x.astype(np.float64)
    mono -= mono.mean()
    out = []
    for ms in range(min_ms, max_ms + 1, step_ms):
        lag = rate * ms // 1000
        if lag >= len(mono):
            break
        a, b = mono[:-lag], mono[lag:]
        denom = (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-30)
        out.append((ms, float((a * b).sum() / denom)))
    return out


def stft_mag(x: np.ndarray, nfft: int = 4096, hop: int = 2048):
    w = np.hanning(nfft)
    frames = []
    for s in range(0, len(x) - nfft, hop):
        frames.append(np.abs(np.fft.rfft(x[s:s + nfft] * w)))
    return np.array(frames)  # [t, nfft/2+1]


def alias_mirror(mag: np.ndarray, rate: int) -> float:
    """Корреляция низа с зеркальной верхней полосой вокруг 12 кГц.

    Сигнал, реально сэмплированный на Fs_in < 24 кГц и проигранный на 48 кГц,
    имеет спектр X(f) и зеркальную копию вокруг Fs_in/2 → в записи 48 кГц
    полосы [0;Fs/4] и [Fs/4;Fs/2] скоррелированы (отражение вокруг Fs/4).
    Для чистого 48-кГц контента корреляция близка к нулю.
    """
    freqs = np.fft.rfftfreq(4096, d=1.0 / rate)
    fs4 = rate / 4.0
    lo = (freqs >= 0.5e3) & (freqs <= fs4 * 0.95)
    bin_lo = np.where(lo)[0]
    # отражение частоты f вокруг fs4 → fs4 + (fs4 - f)
    f_lo = freqs[bin_lo]
    f_hi = 2 * fs4 - f_lo
    bin_hi = np.round(f_hi / rate * 4096).astype(int)
    ok = (bin_hi < mag.shape[1]) & (bin_hi > 0)
    lo_m = mag[:, bin_lo[ok]]
    hi_m = mag[:, bin_hi[ok]]
    a = lo_m - lo_m.mean(axis=0, keepdims=True)
    b = hi_m - hi_m.mean(axis=0, keepdims=True)
    denom = np.sqrt((a * a).sum(axis=0) * (b * b).sum(axis=0)) + 1e-30
    corr = (a * b).sum(axis=0) / denom
    return float(np.median(corr))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('capture', help='audio_capture_port0.raw')
    p.add_argument('--rate', type=int, default=48000)
    p.add_argument('--top', type=int, default=12, help='лагов в выводе')
    args = p.parse_args(argv)

    blocks, idxs = read_port0(args.capture)
    if len(blocks) == 0:
        print('нет записей порта 0', file=sys.stderr)
        return 2
    gaps = int((np.diff(idxs) % 8 != 1).sum())
    print(f'блоков={len(blocks)} idx {idxs[0]}..{idxs[-1]} гэпов={gaps} (счётчик слота mod 8)')
    # 2048 f32 = 256 кадров × 8 каналов interleaved (порт 0 открыт на 8ch)
    mix = blocks[:, 0::8].reshape(-1)   # канал 0 (L) непрерывной лентой

    print('\n[A] луп-свип (мс, corr) — пик > 0.6 = зацикленный фрагмент:')
    sweep = loop_sweep(mix, args.rate)
    for ms, c in sorted(sweep, key=lambda t: -t[1])[:args.top]:
        print(f'  {ms:5d} мс  r={c:.3f}')

    print('\n[B] алиасинг-зеркало вокруг 12 кГц (медиана corr):')
    mag = stft_mag(mix)
    print(f'  mirror-corr = {alias_mirror(mag, args.rate):.3f} '
          f'(> 0.4 = голос сабмитится без ресемплинга)')

    print('\n[C] контроль (r18): плоскостность/АМ:')
    eps = 1e-12
    flat = np.exp(np.log(mag + eps).mean(axis=1)) / (mag.mean(axis=1) + eps)
    win = args.rate // 20
    env = np.abs(mix[:len(mix) // win * win]).reshape(-1, win).mean(axis=1)  # 50 мс огибающая
    env -= env.mean()
    ac = np.correlate(env, env, 'full')[len(env) - 1:]   # ac[0] = lag 0
    ac /= (ac[0] + 1e-30)
    lo_ms, hi_ms = 80, 250                      # окно 4–12.5 Гц
    lo, hi = lo_ms * args.rate // 1000 // (args.rate // 20), hi_ms * args.rate // 1000 // (args.rate // 20)
    seg = ac[lo:hi]
    am_peak_ms = lo_ms + int(np.argmax(seg)) * 50 if len(seg) and seg.max() > 0.2 else -1
    print(f'  flatness: p25={np.percentile(flat, 25):.2f} '
          f'p50={np.percentile(flat, 50):.2f} p75={np.percentile(flat, 75):.2f}')
    print(f'  АМ: пик огибающей ~{am_peak_ms} мс (r={seg.max() if len(seg) else 0:.2f}; '
          f'7–8 Гц = 125–143 мс)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
