#!/usr/bin/env python3
"""Парсер вывода probe v6 (ia3_feedprobe) -> файлы состояния для харнесса.

Вход: diag-текст host-run'а со строками
    [fmod-probe-state] f=0062A8E0 r26=%08x r28=%08x r29=%08x r2=%08x
    [fmod-probe-sec]   f=0062A8E0 r26+00: <8 слов>
    [fmod-probe-sec]   f=0062A8E0 r26+1C00: <4 слова>
    [fmod-probe-toc]   f=0062A8E0: <8 слов>
    [fmod-probe-sec]   f=0062A8E0 r26+28A50: <8 слов>
    [fmod-probe-ch]    f=0062A8E0 k=0: <28 слов>
    [fmod-probe-out]   f=0062A8E0: <8 слов>
    [f62-force]        enter/done
Выход: для каждой capture — один файл состояния (режим `replay` харнесса) +
сводка (сколько снятий, у скольких каналы активны, r26-базы, счётчик кадров).

Использование:
    python3 tools/parse_fmod_state.py <diag.txt> [--out-dir DIR]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

STATE_RE = re.compile(
    r"\[fmod-probe-state\] f=(\w+) r26=([0-9a-f]+) r28=([0-9a-f]+) "
    r"r29=([0-9a-f]+) r2=([0-9a-f]+)")
SEC_RE = re.compile(r"\[fmod-probe-sec\]\s+f=(\w+) r26\+(\w+): ([0-9a-f ]+)")
TOC_RE = re.compile(r"\[fmod-probe-toc\]\s+f=(\w+): ([0-9a-f ]+)")
CH_RE = re.compile(r"\[fmod-probe-ch\]\s+f=(\w+) k=(\d+): ([0-9a-f ]+)")
OUT_RE = re.compile(r"\[fmod-probe-out\]\s+f=(\w+): ([0-9a-f ]+)")
FORCE_RE = re.compile(r"\[f62-force\] (enter|done) f=(\w+)(?: n=(\d+))?[^ ]* ?(.*)")

SEC_OFFSETS = {"00": 0x0, "1C00": 0x1C00, "28A50": 0x28A50}


class Capture:
    def __init__(self, func, r26, r28, r29, r2):
        self.func = func
        self.r26, self.r28, self.r29, self.r2 = r26, r28, r29, r2
        self.sec26 = []
        self.sec1c00 = []
        self.sec28a50 = []
        self.toc = []
        self.chans = {}   # k -> words
        self.out4880 = []
        self.forced = False

    def state_file_text(self) -> str:
        lines = [
            f"r26={self.r26} r28={self.r28} r29={self.r29} r2={self.r2}",
        ]
        if self.sec26:
            lines.append("sec26=" + " ".join(self.sec26))
        if self.sec1c00:
            lines.append("sec1c00=" + " ".join(self.sec1c00))
        if self.toc:
            lines.append("toc=" + " ".join(self.toc))
        if self.sec28a50:
            lines.append("sec28a50=" + " ".join(self.sec28a50))
        for k in sorted(self.chans):
            lines.append(f"ch{k}=" + " ".join(self.chans[k]))
        return "\n".join(lines) + "\n"

    def summary(self) -> str:
        words = lambda w: [int(x, 16) for x in w] if w else []
        s26 = words(self.sec26)
        chan_count = s26[1] if len(s26) > 1 else 0
        pending = words(self.sec1c00)
        pending_frames = pending[3] if len(pending) > 3 else 0
        ch_active = sum(1 for c in self.chans.values()
                        if any(int(x, 16) != 0 for x in c))
        return (f"{self.func} r26=0x{self.r26} channels={chan_count} "
                f"pending_frames={pending_frames} nonzero_ch_records={ch_active} "
                f"forced={self.forced}")


def parse(text: str) -> list[Capture]:
    caps: list[Capture] = []
    cur: Capture | None = None
    for line in text.splitlines():
        m = STATE_RE.search(line)
        if m:
            cur = Capture(m.group(1), m.group(2), m.group(3), m.group(4), m.group(5))
            caps.append(cur)
            continue
        if cur is None:
            continue
        m = SEC_RE.search(line)
        if m:
            words = m.group(3).split()
            off = m.group(2)
            if off == "00":
                cur.sec26 = words
            elif off == "1C00":
                cur.sec1c00 = words
            elif off == "28A50":
                cur.sec28a50 = words
            continue
        m = TOC_RE.search(line)
        if m:
            cur.toc = m.group(2).split()
            continue
        m = CH_RE.search(line)
        if m:
            cur.chans[int(m.group(2))] = m.group(3).split()
            continue
        m = OUT_RE.search(line)
        if m:
            cur.out4880 = m.group(2).split()
            continue
        if "[f62-force] enter" in line:
            cur.forced = True
    return caps


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("diag", type=Path)
    ap.add_argument("--out-dir", type=Path, default=Path("."))
    args = ap.parse_args()
    text = args.diag.read_text(encoding="utf-8", errors="replace")
    caps = parse(text)
    if not caps:
        print("нет [fmod-probe-*] захватов в", args.diag, file=sys.stderr)
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for i, cap in enumerate(caps):
        out = args.out_dir / f"fmod-state-{i:02d}-{cap.func}.txt"
        out.write_text(cap.state_file_text(), encoding="utf-8")
        print(f"{out.name}: {cap.summary()}")
    print(f"всего захватов: {len(caps)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
