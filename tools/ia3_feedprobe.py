#!/usr/bin/env python3
"""ia3-feedprobe v3 (r22, трек A): рантайм-зонд фіда ресемплера.

v2 втручався перед ЄДИНИМ відомим call-site (lr=0x0062BD78, loc_0062BD64).
Хост-рани ф17i–k показали: музика в меню грає (audio-peak 0.09 avg), але
[ia3-feed] мовчить — тож зонд розширено:

  * ANCHOR_RE — УСІ call-sites func_005133A0 (будь-який lr): decode
    FMOD-кодека (зззз-ланцюг 62A8E0->62BD64->5133A0, nf=(len>>5)*56);
  * IMA_RE — УСІ call-sites func_00513908 (Mode-2 IMA, сусідній декодер
    того ж FMOD-сімейства): друк сирого r5 як nf2, формула nf для нього
    не підтверджена (BUGS B-022 r22 ф11: «Mode-2 не патчится» — але зонд
    читальний, не фікс).

Меню-музыка тоже идет через FMOD-кодек; если её декодер — 5133A0 или
513908, следующий хост-ран даст nf=/nf2= прямо из меню (трек A без
геймплея). Активується env IA3_FEEDPROBE=1 у рантаймі; без нього зонди
мертві (один static-чек).

Відповідь на головне питання: чи фід np=4–5 є голодом слабкого CPU
(на швидкому хості CI має бути np>=20, тобто nf>=320) або дизайном
апстріма (280–1120).

Ідемпотентний (marker IA3-FEEDPROBE). Отчет: JSON + консоль.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ANCHOR_RE = re.compile(
    r"^(?P<ind>[ \t]*)ctx->lr = 0x[0-9A-Fa-f]+; func_005133A0\(ctx\); DRAIN_TRAMPOLINE\(ctx\);[ \t]*$",
    re.M,
)
IMA_RE = re.compile(
    r"^(?P<ind>[ \t]*)ctx->lr = 0x[0-9A-Fa-f]+; func_00513908\(ctx\); DRAIN_TRAMPOLINE\(ctx\);[ \t]*$",
    re.M,
)
MARK = "ia3-feedprobe"
INCLUDES = "#include <stdio.h>\n#include <stdlib.h>\n"
PROBE_TMPL = (
    "{ind}{{ static int _ia3_on = -1; if (_ia3_on < 0) {{ _ia3_on = getenv(\"IA3_FEEDPROBE\") ? 1 : 0; }} "
    "if (_ia3_on) {{ uint32_t _ia3_nfv = ((uint32_t)ctx->gpr[5] >> 5) * 56u; "
    "fprintf(stderr, \"[ia3-feed] nf=%u\\n\", _ia3_nfv); }} }} "
    "/* ia3-feedprobe v3: runtime feed-depth probe, all call sites of 5133A0, env-gated */"
)
IMA_TMPL = (
    "{ind}{{ static int _ia3_on = -1; if (_ia3_on < 0) {{ _ia3_on = getenv(\"IA3_FEEDPROBE\") ? 1 : 0; }} "
    "if (_ia3_on) {{ "
    "fprintf(stderr, \"[ia3-feed2] r5=%u\\n\", (uint32_t)ctx->gpr[5]); }} }} "
    "/* ia3-feedprobe v3: Mode-2 IMA (513908) raw arg probe, env-gated */"
)


def patch_source(text: str, where: str, report: dict) -> str:
    if MARK in text:
        report["skipped_already"].append(where)
        return text
    if "#include <stdio.h>" not in text:
        m = re.search(r"^#include[^\n]*\n", text, re.M)
        if m:
            text = text[:m.start()] + INCLUDES + text[m.start():]
        else:
            text = INCLUDES + text
    n_before = report["insertions"]
    for regex, tmpl in ((ANCHOR_RE, PROBE_TMPL), (IMA_RE, IMA_TMPL)):
        matches = list(regex.finditer(text))
        if not matches:
            continue
        out = []
        last = 0
        for mm in matches:
            out.append(text[last:mm.start()])
            out.append(tmpl.format(ind=mm.group("ind")) + "\n")
            out.append(mm.group(0))
            last = mm.end()
            report["insertions"] += 1
        text = "".join(out) + text[last:]
    if report["insertions"] == n_before:
        report["anchor_not_found"].append(where)
        return text
    report["patched"].append(where)
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--recompiled", required=True)
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    root = Path(args.recompiled)
    report: dict = {"patched": [], "skipped_already": [], "anchor_not_found": [], "insertions": 0}
    if not root.is_dir():
        report["status"] = "failed"
        report["detail"] = f"{root} не каталог"
        print(f"::error::ia3-feedprobe: {root} не каталог")
        Path(args.report or "feedprobe_report.json").write_text(
            json.dumps(report, indent=1), encoding="utf-8")
        return 2
    sources = sorted(set(root.rglob("*.c")) | set(root.rglob("*.cpp")))
    report["files_scanned"] = len(sources)
    for src in sources:
        try:
            text = src.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        new = patch_source(text, str(src.relative_to(root)), report)
        if new != text:
            src.write_text(new, encoding="utf-8")
    ok = len(report["patched"]) >= 1 or len(report["skipped_already"]) >= 1
    tag = "::notice title=ia3-feedprobe::" if ok else "::warning title=ia3-feedprobe::"
    print(tag + f"patched={len(report['patched'])} skipped={len(report['skipped_already'])} "
          f"anchor_missing={len(report['anchor_not_found'])}")
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"ia3-feedprobe: patched={report['patched']} insertions={report['insertions']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
