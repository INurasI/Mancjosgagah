#!/usr/bin/env python3
"""ia3-holdfix v1 (r22): удержание последнего валидного сэмпла в pong-буфере.

Механизм зззз (доказан в r22, BUGS.md): ресемплер func_0062A8E0 на СТАРТЕ
каждого 512-выходного чанка читает carry = pong[(sample_idx mod 56)+consumed]
(PPC 62AC08..62AC20). Декодер func_005133A0 (VQ, 56 float на 32-байтный пакет)
пишет только pong[0..nf), nf = (len>>5)*56, где len задаёт вызывающий
(struct+0x10). При коротком фиде np=4..5 (nf<=280) carry-индекс 256..311
попадает в НИКОГДА-не-писанные ячейки pong (регион [0x4880,0x5A50)=1140 float)
-> carry=0 -> y0=lerp(0,x0,fr0=0)=0 -> один нулевой сэмпл на чанк -> гудок
~94 Гц ("зззз") в ~48% чанков (захват g22, port0).

Фикс: ПЕРЕД вызовом декодера в пути mode-1 (loc_0062BD64, bl 5133A0) после
вычисления r3=pong, r5=len дополнить pong[nf..1140) значением pong[nf-1]
(последний валидный сэмпл предыдущего декода). Тогда carry читает hold вместо
нулей. На реальном HW фид никогда не короче (np>=20), поэтому поведение
идентично оригиналу; на нашем хосте hold вместо нуля (лёгкий сустейн вместо
гудка). Режим mode-2 (IMA 513908) не патчится: границы его региона не
подтверждены.

Скрипт идемпотентен: повторный запуск изменений не вносит.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ANCHOR = "ctx->lr = 0x0062BD78; func_005133A0(ctx); DRAIN_TRAMPOLINE(ctx);"
FUNC = re.compile(r"^void func_0062A8E0\(ppu_context\* ctx\) \{", re.M)
MARK = "ia3-holdfix"
HOLDFIX = (
    "        { uint64_t _ia3_pong = ctx->gpr[3];"
    " uint32_t _ia3_nf = ((uint32_t)ctx->gpr[5] >> 5) * 56u;"
    " if (_ia3_nf > 0u && _ia3_nf < 1140u)"
    " { uint32_t _ia3_last = vm_read32(_ia3_pong + (uint64_t)(_ia3_nf - 1u) * 4u);"
    " for (uint32_t _ia3_i = _ia3_nf; _ia3_i < 1140u; _ia3_i++)"
    " { vm_write32(_ia3_pong + (uint64_t)_ia3_i * 4u, _ia3_last); } } }"
    " /* ia3-holdfix v1: r22 carry reads unwritten pong on short feed; hold last sample */"
)


def patch_source(text: str, where: str, report: dict) -> str:
    if MARK in text:
        report["skipped_already"].append(where)
        return text
    if not FUNC.search(text):
        report["func_not_found"].append(where)
        return text
    hits = text.count(ANCHOR)
    if hits == 0:
        report["anchor_not_found"].append(where)
        return text
    if hits > 1:
        report["anchor_ambiguous"].append(where)
        return text
    needle = "        " + ANCHOR
    idx = text.index(needle)
    patched = text[:idx] + HOLDFIX + "\n" + text[idx:]
    report["patched"].append(where)
    report["insertions"] += 1
    return patched


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--recompiled", required=True, help="каталог recompiled/ после лифтинга")
    ap.add_argument("--report", default="", help="путь JSON-отчёта (опционально)")
    args = ap.parse_args()

    root = Path(args.recompiled)
    if not root.is_dir():
        print(f"::error::ia3-holdfix: {root} не каталог")
        return 2

    report: dict = {"patched": [], "skipped_already": [], "func_not_found": [],
                    "anchor_not_found": [], "anchor_ambiguous": [], "insertions": 0}
    cs = sorted(root.glob("modules/*/source/*.c"))
    if not cs:
        print("::error::ia3-holdfix: нет *.c в modules/*/source/")
        return 2
    for c in cs:
        text = c.read_text(encoding="utf-8", errors="replace")
        new = patch_source(text, str(c.relative_to(root)), report)
        if new != text:
            c.write_text(new, encoding="utf-8")

    ok = len(report["patched"]) == 1 or (len(report["patched"]) == 0 and len(report["skipped_already"]) >= 1)
    line = ("::notice title=ia3-holdfix::" if ok else "::warning title=ia3-holdfix::")
    line += f"patched={len(report['patched'])} skipped={len(report['skipped_already'])} " \
            f"func_missing={len(report['func_not_found'])} anchor_missing={len(report['anchor_not_found'])}"
    print(line)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, indent=1), encoding="utf-8")
    # строка для diag-канала
    print(f"ia3-holdfix: patched={report['patched']} skipped={report['skipped_already']} "
          f"func_missing={report['func_not_found']} anchor_missing={report['anchor_not_found']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
