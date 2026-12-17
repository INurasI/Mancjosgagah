#!/usr/bin/env python3
"""Сборка ppu_recomp.h для изолированного харнесса ресемплера (трек A, ф17t).

lift-src.zip содержит только generated-C (modules/*/ppu/*.cpp + ppu_hle_nids.cpp),
без настоящего ppu_recomp.h (он пишется в полный lift-вывод). Этот билдер
восстанавливает заголовок механически:

  1. Если в каталоге источников есть настоящий ppu_recomp.h — используется он.
  2. Иначе: tools/harness/ppu_recomp_preamble.h (verbatim-копия HEADER_PREAMBLE
     из sp00nznet/ps3recomp @ e85647a tools/ppu_lifter.py) + прототипы всех
     func_XXXXXXXX, найденных в .cpp корпуса (то же поведение, что emit_header
     лифтера: определённые + внешние вызываемые).

Использование:
    python3 tools/build_harness_header.py <lift-src-dir> <out.h>
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PREAMBLE_PATH = (Path(__file__).resolve().parent / "harness" / "ppu_recomp_preamble.h")
FUNC_DEF_RE = re.compile(
    r"^void (?:__attribute__\(\(weak\)\) )?(func_[0-9A-Fa-f]{8})\(ppu_context\* ctx\) \{", re.M)
FUNC_CALL_RE = re.compile(r"\b(func_[0-9A-Fa-f]{8})\s*\(")


def collect_functions(src_dir: Path) -> tuple[set[str], set[str]]:
    defined: set[str] = set()
    called: set[str] = set()
    for src in sorted(set(src_dir.rglob("*.cpp"))):
        text = src.read_text(encoding="utf-8", errors="replace")
        defined |= set(FUNC_DEF_RE.findall(text))
        called |= set(FUNC_CALL_RE.findall(text))
    return defined, called


def build_header(src_dir: Path, out_path: Path) -> int:
    sources = sorted(set(src_dir.rglob("*.cpp")))
    if not sources:
        print(f"нет .cpp в {src_dir}", file=sys.stderr)
        return 2
    existing = sorted(set(src_dir.rglob("ppu_recomp.h")))
    if existing:
        out_path.write_bytes(existing[0].read_bytes())
        print(f"header: настоящий ppu_recomp.h найден ({existing[0].relative_to(src_dir)}) -> {out_path}")
        return 0
    defined, called = collect_functions(src_dir)
    if not defined:
        print("func_* определения не найдены", file=sys.stderr)
        return 3
    lines = [PREAMBLE_PATH.read_text(encoding="utf-8")]
    lines.append("\n/* Прототипы: определённые в корпусе + внешние вызываемые\n"
                 " * (повторяет emit_header лифтера). */\n")
    lines.append("#ifdef __cplusplus\nextern \"C\" {\n#endif\n")
    for fn in sorted(defined):
        lines.append(f"void {fn}(ppu_context* ctx);\n")
    for fn in sorted(called - defined):
        lines.append(f"void {fn}(ppu_context* ctx); /* external */\n")
    lines.append("#ifdef __cplusplus\n}\n#endif\n")
    out_path.write_text("".join(lines), encoding="utf-8")
    print(f"header: defined={len(defined)} external={len(called - defined)} -> {out_path}")
    return 0


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    return build_header(Path(sys.argv[1]), Path(sys.argv[2]))


if __name__ == "__main__":
    sys.exit(main())
