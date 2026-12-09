#!/usr/bin/env python3
"""Статистика полноты PPU/SPU-рекомпиляции (Этап 2, гейт).

Собирает counts из артефактов ps3recomp (functions.json, imports.json, inventory.json,
логи лифтера) и проверяет гейт: достаточно ли полно рекомпиляция, чтобы идти на Android.

Использование:
    python3 tools/recomp_stats.py --dir recompiled/ --out recomp-stats.json
    python3 tools/recomp_stats.py --dir recompiled/ --min-coverage 0.95
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load_json(path: Path) -> dict | list | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def count_functions(data: dict | list | None) -> tuple[int, int]:
    """Вернуть (всего, рекомпилировано) из functions.json разных форматов."""
    if data is None:
        return 0, 0
    if isinstance(data, list):
        total = len(data)
        done = sum(1 for f in data if isinstance(f, dict) and f.get("lifted", True))
        return total, done
    if isinstance(data, dict):
        total = int(data.get("total", data.get("found", 0)))
        done = int(data.get("lifted", data.get("recompiled", total)))
        return total, done
    return 0, 0


def collect(directory: Path) -> dict:
    stats: dict = {"ppu": {}, "spu": {}, "imports": {}, "unsupported": []}
    ppu_total, ppu_done = count_functions(load_json(directory / "EBOOT.functions.json"))
    stats["ppu"] = {"found": ppu_total, "recompiled": ppu_done,
                    "unhandled": ppu_total - ppu_done}
    imports = load_json(directory / "EBOOT.imports.json")
    if isinstance(imports, list):
        stats["imports"] = {"total": len(imports),
                            "resolved": sum(1 for i in imports
                                            if isinstance(i, dict) and i.get("resolved", True))}
    inv = load_json(directory / "inventory.json")
    if isinstance(inv, dict):
        progs = inv.get("programs", inv)
        if isinstance(progs, list):
            stats["spu"] = {"programs": len(progs),
                            "supported": sum(1 for p in progs
                                             if isinstance(p, dict) and p.get("status") == "supported")}
    log = directory / "lift.log"
    if log.exists():
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if "unsupported" in line.lower() or "неподдерж" in line.lower():
                stats["unsupported"].append(line.strip())
    return stats


def gate(stats: dict, min_coverage: float) -> tuple[bool, str]:
    ppu = stats.get("ppu", {})
    total, done = ppu.get("found", 0), ppu.get("recompiled", 0)
    if total == 0:
        return False, "PPU-функции не найдены (нет EBOOT.functions.json) — рекомпиляция не запускалась"
    cov = done / total if total else 0.0
    if cov < min_coverage:
        return False, f"Покрытие PPU {cov:.1%} ниже порога {min_coverage:.0%}"
    return True, f"Покрытие PPU {cov:.1%} >= {min_coverage:.0%}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Статистика PPU/SPU-рекомпиляции")
    ap.add_argument("--dir", default="recompiled")
    ap.add_argument("--out", default="recomp-stats.json")
    ap.add_argument("--min-coverage", type=float, default=0.95)
    args = ap.parse_args()
    stats = collect(Path(args.dir))
    ok, reason = gate(stats, args.min_coverage)
    stats["gate"] = {"passed": ok, "reason": reason, "min_coverage": args.min_coverage}
    Path(args.out).write_text(json.dumps(stats, indent=2, ensure_ascii=False),
                              encoding="utf-8")
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    print(f"[stats] Гейт: {'PASS' if ok else 'FAIL'} — {reason}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
