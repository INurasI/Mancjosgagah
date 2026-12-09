#!/usr/bin/env python3
"""Анализ PS3 ISO игры Ice Age 3 (Этап 1).

Читает ISO9660-образ (PS3_GAME/USRDIR/...), извлекает PARAM.SFO (Title ID, регион,
версия), находит EBOOT.BIN, PRX и SPU ELF, считает SHA-256, пишет Markdown-отчёт
и JSON. Работает без внешних зависимостей (только stdlib).

Использование:
    python3 tools/iso_analyzer.py game/*.iso --out docs/ISO_ANALYSIS.md --json-out iso-report.json
    python3 tools/iso_analyzer.py --extract game/*.iso --to game/extracted/
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

SECTOR = 2048


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def parse_param_sfo(data: bytes) -> dict:
    """Разобрать PARAM.SFO (PS3): заголовок + таблица ключей."""
    if len(data) < 0x14 or data[:4] != b"\x00PSF":
        return {}
    _magic, _ver, key_start, data_start, _count = struct.unpack_from("<IIIII", data, 0)
    out: dict = {}
    for i in range(_count):
        off = 0x14 + i * 0x10
        if off + 0x10 > len(data):
            break
        key_off, _fmt, value_off, value_len = struct.unpack_from("<IIII", data, off)
        k_start = key_start + key_off
        k_end = data.find(b"\x00", k_start)
        if k_end == -1:
            continue
        key = data[k_start:k_end].decode("ascii", "replace")
        v_start = data_start + value_off
        raw = data[v_start:v_start + value_len]
        out[key] = raw.split(b"\x00")[0].decode("utf-8", "replace")
    return out


class IsoReader:
    """Минимальный ISO9660-ридер (Primary Volume Descriptor + каталоги)."""

    def __init__(self, path: Path):
        self.path = path
        self.f = open(path, "rb")
        self.f.seek(16 * SECTOR)
        pvd = self.f.read(SECTOR)
        if pvd[1:6] != b"CD001":
            raise ValueError("Не ISO9660-образ (нет Primary Volume Descriptor)")
        root = pvd[156:190]
        self.root_lba, self.root_size = struct.unpack_from("<II", root, 2)

    def close(self) -> None:
        self.f.close()

    def read_extent(self, lba: int, size: int) -> bytes:
        self.f.seek(lba * SECTOR)
        return self.f.read(size)

    def list_dir(self, lba: int, size: int) -> list[dict]:
        data = self.read_extent(lba, size)
        entries, pos = [], 0
        while pos + 34 <= len(data):
            rec_len = data[pos]
            if rec_len == 0:
                pos += SECTOR - (pos % SECTOR)
                continue
            rec = data[pos:pos + rec_len]
            lba_e, size_e = struct.unpack_from("<II", rec, 2)
            name_len = rec[32]
            name = rec[33:33 + name_len].decode("ascii", "replace")
            is_dir = bool(rec[25] & 0x02)
            entries.append({"name": name, "lba": lba_e, "size": size_e, "dir": is_dir})
            pos += rec_len
        return entries

    def walk(self, lba: int, size: int, prefix: str = "") -> list[dict]:
        files = []
        for e in self.list_dir(lba, size):
            if e["name"] in (".", ".."):
                continue
            name = e["name"].rstrip(";1")
            path = f"{prefix}{name}"
            if e["dir"]:
                files += self.walk(e["lba"], e["size"], path + "/")
            else:
                files.append({"path": path, "lba": e["lba"], "size": e["size"]})
        return files


def analyze_iso(path: Path) -> dict:
    reader = IsoReader(path)
    try:
        files = reader.walk(reader.root_lba, reader.root_size)
    finally:
        reader.close()
    report: dict = {
        "iso": path.name,
        "iso_size": path.stat().st_size,
        "iso_sha256": sha256_file(path),
        "files": [],
        "param_sfo": {},
        "eboot": None,
        "prx": [],
        "spu_candidates": [],
    }
    for entry in files:
        reader = IsoReader(path)
        try:
            data = reader.read_extent(entry["lba"], entry["size"])
        finally:
            reader.close()
        info = {**entry, "sha256": sha256_bytes(data)}
        report["files"].append(info)
        upper = entry["path"].upper()
        if upper.endswith("PARAM.SFO"):
            report["param_sfo"] = parse_param_sfo(data)
        if upper.endswith("EBOOT.BIN"):
            report["eboot"] = info
        if upper.endswith(".PRX"):
            report["prx"].append(info)
        # SPU ELF: ELF32 big-endian с machine=0x0007 (SPU) или просто ELF внутри USRDIR.
        if data[:4] == b"\x7fELF" and len(data) >= 20:
            machine = struct.unpack_from(">H", data, 18)[0]
            if machine == 0x0007 or upper.endswith(".SPU"):
                report["spu_candidates"].append(info)
    return report


def write_markdown(report: dict, out: Path) -> None:
    sfo = report["param_sfo"]
    lines = [
        "# Отчёт по исходным файлам игры (Этап 1)",
        "",
        "## Источник",
        f"- ISO: `{report['iso']}` ({report['iso_size']} байт)",
        f"- SHA-256 ISO: `{report['iso_sha256']}`",
        "",
        "## Идентификация (PARAM.SFO)",
        f"- Title ID: {sfo.get('TITLE_ID', 'не найден')}",
        f"- Название: {sfo.get('TITLE', 'не найдено')}",
        f"- Версия: {sfo.get('APP_VER', 'не найдена')}",
        f"- Категория: {sfo.get('CATEGORY', 'не найдена')}",
        "",
        "## Модули",
        f"- EBOOT: {report['eboot']['path'] if report['eboot'] else 'не найден'}",
        f"- PRX: {len(report['prx'])} шт.",
        f"- SPU-кандидатов: {len(report['spu_candidates'])} шт.",
        f"- Всего файлов в ISO: {len(report['files'])}",
        "",
        "## Все файлы",
        "| Путь | Размер | SHA-256 |",
        "|---|---|---|",
    ]
    for f in report["files"]:
        lines.append(f"| `{f['path']}` | {f['size']} | `{f['sha256']}` |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Анализ PS3 ISO")
    ap.add_argument("iso", nargs="+", help="Пути к ISO")
    ap.add_argument("--out", default="docs/ISO_ANALYSIS.md")
    ap.add_argument("--json-out", default="iso-report.json")
    args = ap.parse_args()
    reports = []
    for iso in args.iso:
        p = Path(iso)
        if not p.exists():
            print(f"Ошибка: файл не найден: {p}", file=sys.stderr)
            return 2
        print(f"[iso] Анализ {p} ...")
        reports.append(analyze_iso(p))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    write_markdown(reports[0], Path(args.out))
    Path(args.json_out).write_text(
        json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[iso] Отчёт: {args.out}, JSON: {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
