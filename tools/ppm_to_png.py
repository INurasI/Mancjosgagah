#!/usr/bin/env python3
"""PPM (P6) -> PNG, чистый python (zlib/crc32) — для кадров PS3RECOMP_VK_DUMP.

Форк пишет P6 1280x720 по пути PS3RECOMP_VK_DUMP (vk_dump_ppm, rsx_vulkan_backend.c).
В CI снимки копируются драйвером меню и конвертируются в PNG для diag-канала.

Использование: ppm_to_png.py in.ppm [in2.ppm ...] [--outdir DIR]
Имя out: <stem>.png рядом с входом (или в --outdir). Битые/усечённые файлы
пропускаются с warning в stderr (драйвер копирует файл во время записи).
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path


def ppm_parse(data: bytes) -> tuple[int, int, bytes]:
    """P6 header (P6, W H, 255) + raw RGB; tolerant to arbitrary whitespace."""
    if not data.startswith(b"P6"):
        raise ValueError("not P6")
    pos = 2
    fields: list[int] = []
    while len(fields) < 3:
        # skip whitespace/comments
        while pos < len(data) and data[pos] in b" \t\r\n":
            pos += 1
        if pos < len(data) and data[pos:pos + 1] == b"#":
            while pos < len(data) and data[pos] not in b"\r\n":
                pos += 1
            continue
        start = pos
        while pos < len(data) and data[pos:pos + 1].isdigit():
            pos += 1
        if pos == start:
            raise ValueError("bad header")
        fields.append(int(data[start:pos]))
    pos += 1  # single whitespace after maxval
    w, h, maxv = fields
    if maxv != 255:
        raise ValueError("maxval != 255")
    need = w * h * 3
    if len(data) - pos < need:
        raise ValueError(f"truncated: need {need}, have {len(data) - pos}")
    return w, h, data[pos:pos + need]


def png_chunk(tag: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + tag + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))


def ppm_to_png_bytes(data: bytes) -> bytes:
    w, h, rgb = ppm_parse(data)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # 8-bit RGB
    rows = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    idat = zlib.compress(rows, 6)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", ihdr)
            + png_chunk(b"IDAT", idat) + png_chunk(b"IEND", b""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--outdir", default="")
    args = ap.parse_args(argv)
    ok = 0
    for inp in args.inputs:
        src = Path(inp)
        try:
            data = src.read_bytes()
            png = ppm_to_png_bytes(data)
        except (OSError, ValueError) as exc:
            print(f"ppm_to_png: skip {src.name}: {exc}", file=sys.stderr)
            continue
        out_dir = Path(args.outdir) if args.outdir else src.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        dst = out_dir / (src.stem + ".png")
        dst.write_bytes(png)
        print(f"ppm_to_png: {src.name} -> {dst.name} ({len(png)} bytes)")
        ok += 1
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
