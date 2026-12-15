#!/usr/bin/env python3
"""ia3-feedprobe v1 (r22, трек A): рантайм-зонд фіда ресемплера.

Вставляє в generated-C перед bl 5133A0 (loc_0062BD64, та сама точка, що й
holdfix) env-гейтований друк nf=(len>>5)*56 — кількість float, яку upstream
кормить декодеру за виклик. Запускається В CI перед host-run (головний
запуск гри); в APK-збірці цього кроку немає. Активується env
IA3_FEEDPROBE=1 у рантаймі; без нього зонди мертві (один static-чек).

Відповідь на головне питання: чи фід np=4–5 є голодом слабкого CPU
(на швидкому хості CI має бути np>=20) або дизайном апстріма.

Ідемпотентний (marker IA3-FEEDPROBE). Отчет: JSON + консоль.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ANCHOR_RE = re.compile(
    r"^(?P<ind>[ \t]*)ctx->lr = 0x0062BD78; func_005133A0\(ctx\); DRAIN_TRAMPOLINE\(ctx\);[ \t]*$",
    re.M,
)
MARK = "ia3-feedprobe"
INCLUDES = "#include <stdio.h>\n#include <stdlib.h>\n"
PROBE_TMPL = (
    "{ind}{{ static int _ia3_on = -1; if (_ia3_on < 0) {{ _ia3_on = getenv(\"IA3_FEEDPROBE\") ? 1 : 0; }} "
    "if (_ia3_on) {{ uint32_t _ia3_nfv = ((uint32_t)ctx->gpr[5] >> 5) * 56u; "
    "fprintf(stderr, \"[ia3-feed] nf=%u\\n\", _ia3_nfv); }} }} "
    "/* ia3-feedprobe v1: runtime feed-depth probe, env-gated */"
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
    matches = list(ANCHOR_RE.finditer(text))
    if not matches:
        report["anchor_not_found"].append(where)
        return text
    out = []
    last = 0
    for mm in matches:
        out.append(text[last:mm.start()])
        out.append(PROBE_TMPL.format(ind=mm.group("ind")) + "\n")
        out.append(mm.group(0))
        last = mm.end()
        report["insertions"] += 1
    out.append(text[last:])
    report["patched"].append(where)
    return "".join(out)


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
