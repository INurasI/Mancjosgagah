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
# v4: entry probes of the FMOD family (BUGS B-022 r22 ф11/ф14 hunt list).
# The menu music decoded through NEITHER 5133A0 nor 513908 (run 49822038179:
# probes silent while audio peaks 0.09 avg) -- print which family functions
# actually execute, rate-limited. Addresses = known chain members.
FMOD_FUNCS = (
    "005133A0",   # codec decode, зззз-цепочка
    "00513908",   # Mode-2 IMA decode
    "00507AA0",   # FMOD DSP descriptor: единственный bl 62A8E0
    "0062A8E0",   # ресемплер (pong-читатель)
    "0053FA10",   # цепочка фіда
    "004FF310",   # init/подготовка
    "0055D0A0",   # init із 507AA0 (6 буферних)
    "0062BD64",   # loc-вызывающий decode
)
ENTRY_RE_T = (
    r"^(?P<ind>[ \t]*)void func_{addr}\(ppu_context\* ctx\) \{{[ \t]*$"
)
# v6: 62A8E0/62BD64 — снятие РЕАЛЬНОГО состояния (r26-структура, счётчик
# кадров, TOC-константы, синтез-таблица) для офлайн-реплея в харнессе
# (tools/harness). Формат слов: vm_read32 (big-endian гость как host u32).
STATE_FUNCS = ("0062A8E0", "0062BD64", "00507AA0", "005133A0", "00513908")
# v6b: форс-вызов 62A8E0 из 507AA0 (единственного bl-сайта) — env IA3_FORCE62.
# В меню 62A8E0 не вызывается сам (музыка идёт мимо ресемплера), поэтому
# пассивный дамп состояния + форс дают реальный расклад r26-структуры.
FORCE_FUNC = "00507AA0"
FORCE_PROBE_T = (
    "{ind}{{ static unsigned _f62n = 0; const ppu_mm _mm = ppu_mm_take(); (void)_mm; "
    "if (_f62n < 6 || (_f62n % 500) == 0) {{ "
    "uint32_t _r8 = (uint32_t)ctx->gpr[8], _r6 = (uint32_t)ctx->gpr[6]; "
    "if (_r8 >= 0x10000u && _r8 < 0x80000000u) {{ "
    "fprintf(stderr, \"[f62-struct] f={addr} n=%u r8=%08x r6=%08x r2=%08x\\n\", _f62n, _r8, _r6, (uint32_t)ctx->gpr[2]); "
    "fprintf(stderr, \"[f62-struct] r8+1C08: %08x %08x %08x %08x %08x %08x %08x\\n\", "
    "vm_read32(_r8+0x1C08), vm_read32(_r8+0x1C10), vm_read32(_r8+0x1C18), vm_read32(_r8+0x1C20), "
    "vm_read32(_r8+0x1C28), vm_read32(_r8+0x1C30), vm_read32(_r8+0x1C34)); "
    "}} }} _f62n++; }} "
    "/* ia3-feedprobe v7: 507AA0 r8-struct dump (audio bases), env-gated */"
    "/* ia3-feedprobe v6b: forced 62A8E0 call from 507AA0, env IA3_FORCE62 */"
)
STATE_PROBE_T = (
    "{ind}{{ static unsigned _sp_n = 0; const ppu_mm _mm = ppu_mm_take(); (void)_mm; "
    "uint32_t _s26q = (uint32_t)ctx->gpr[26]; "
    "if ((_sp_n < 6 || (_sp_n % 500) == 0) && _s26q >= 0x10000u && _s26q < 0x80000000u) {{ "
    "uint32_t _s26 = _s26q, _s28 = (uint32_t)ctx->gpr[28], "
    "_s29 = (uint32_t)ctx->gpr[29], _s2 = (uint32_t)ctx->gpr[2]; "
    "fprintf(stderr, \"[fmod-probe-state] f={addr} r26=%08x r28=%08x r29=%08x r2=%08x\\n\", _s26, _s28, _s29, _s2); "
    "fprintf(stderr, \"[fmod-probe-sec] f={addr} r26+00: %08x %08x %08x %08x %08x %08x %08x %08x\\n\", "
    "vm_read32(_s26+0x0), vm_read32(_s26+0x4), vm_read32(_s26+0x8), vm_read32(_s26+0xC), "
    "vm_read32(_s26+0x10), vm_read32(_s26+0x14), vm_read32(_s26+0x18), vm_read32(_s26+0x1C)); "
    "fprintf(stderr, \"[fmod-probe-sec] f={addr} r26+1C00: %08x %08x %08x %08x\\n\", "
    "vm_read32(_s26+0x1C00), vm_read32(_s26+0x1C04), vm_read32(_s26+0x1C08), vm_read32(_s26+0x1C0C)); "
    "fprintf(stderr, \"[fmod-probe-toc] f={addr}: %08x %08x %08x %08x %08x %08x %08x %08x\\n\", "
    "vm_read32(_s2-0x7CF0ULL), vm_read32(_s2-0x7CE8ULL), vm_read32(_s2-0x7CACULL), vm_read32(_s2-0x7CA8ULL), "
    "vm_read32(_s2-0x7CA4ULL), vm_read32(_s2-0x7C9CULL), vm_read32(_s2-0x7C98ULL), vm_read32(_s2-0x7C90ULL)); "
    "fprintf(stderr, \"[fmod-probe-toc2] f={addr}: %08x %08x %08x %08x %08x %08x %08x %08x\\n\", "
    "vm_read32(_s2-0x7D00ULL), vm_read32(_s2-0x7D04ULL), vm_read32(_s2-0x7CB0ULL), vm_read32(_s2-0x7CBCULL), "
    "vm_read32(_s2-0x7C4CULL), vm_read32(_s2-0x7C50ULL), vm_read32(_s2-0x7C40ULL), vm_read32(_s2-0x7C80ULL)); "
    "fprintf(stderr, \"[fmod-probe-sec] f={addr} r26+28A50: %08x %08x %08x %08x %08x %08x %08x %08x\\n\", "
    "vm_read32(_s26+0x28A50ULL), vm_read32(_s26+0x28A54ULL), vm_read32(_s26+0x28A58ULL), vm_read32(_s26+0x28A5CULL), "
    "vm_read32(_s26+0x28A60ULL), vm_read32(_s26+0x28A64ULL), vm_read32(_s26+0x28A68ULL), vm_read32(_s26+0x28A6CULL)); "
    "{{ uint32_t _cc = vm_read32(_s26+0x4); "
    "for (uint32_t _k = 0; _k < 2 && _k < _cc; _k++) {{ "
    "uint32_t _b = _s26 + 8 + _k * 0x70; "
    "fprintf(stderr, \"[fmod-probe-ch] f={addr} k=%u:\", _k); "
    "for (int _w = 0; _w < 28; _w++) fprintf(stderr, \" %08x\", vm_read32(_b + 4 * _w)); "
    "fprintf(stderr, \"\\n\"); }} "
    "fprintf(stderr, \"[fmod-probe-out] f={addr}:\"); "
    "for (int _w = 0; _w < 8; _w++) fprintf(stderr, \" %08x\", vm_read32(_s26 + 0x4880 + 4 * _w)); "
    "fprintf(stderr, \"\\n\"); }} "
    "}} _sp_n++; }} "
    "/* ia3-feedprobe v6: 62A8E0/62BD64 state dump (r26-struct + TOC), env-gated */"
)

GLOBAL_PROBE_T = (
    r"""{ind}{{ static unsigned _gs_n = 0; const ppu_mm _mm = ppu_mm_take(); (void)_mm;
    {ind}  if (_gs_n < 4 || (_gs_n % 200) == 0) {{
    {ind}  uint32_t _t2 = (uint32_t)ctx->gpr[2];
    {ind}  if (_t2 >= 0x10000u && _t2 < 0x80000000u) {{
    {ind}    uint32_t _p26 = vm_read32(_t2 - 0x7D00ULL), _p30 = vm_read32(_t2 - 0x7C4CULL), _p24 = vm_read32(_t2 - 0x7C80ULL);
    {ind}    fprintf(stderr, "[fmod-global] f={addr} n=%u toc=%08x p26=%08x p30=%08x p24=%08x\n", _gs_n, _t2, _p26, _p30, _p24);
    {ind}    fprintf(stderr, "[fmod-gtoc] f={addr}: %08x %08x %08x %08x %08x %08x %08x %08x\n",
    {ind}      vm_read32(_t2-0x7D00ULL), vm_read32(_t2-0x7D04ULL), vm_read32(_t2-0x7CB0ULL), vm_read32(_t2-0x7CBCULL),
    {ind}      vm_read32(_t2-0x7C4CULL), vm_read32(_t2-0x7C50ULL), vm_read32(_t2-0x7C40ULL), vm_read32(_t2-0x7C80ULL));
    {ind}    if (_p26 >= 0x10000u && _p26 < 0x80000000u) {{
    {ind}      fprintf(stderr, "[fmod-g26] f={addr} p26+00: %08x %08x %08x %08x %08x %08x %08x %08x\n",
    {ind}        vm_read32(_p26+0x0), vm_read32(_p26+0x4), vm_read32(_p26+0x8), vm_read32(_p26+0xC),
    {ind}        vm_read32(_p26+0x10), vm_read32(_p26+0x14), vm_read32(_p26+0x18), vm_read32(_p26+0x1C));
    {ind}      fprintf(stderr, "[fmod-g26] f={addr} p26+1C00: %08x %08x %08x %08x\n",
    {ind}        vm_read32(_p26+0x1C00), vm_read32(_p26+0x1C04), vm_read32(_p26+0x1C08), vm_read32(_p26+0x1C0C));
    {ind}      fprintf(stderr, "[fmod-g26] f={addr} p26+5A50: %08x %08x %08x %08x\n",
    {ind}        vm_read32(_p26+0x5A50), vm_read32(_p26+0x5A54), vm_read32(_p26+0x5A58), vm_read32(_p26+0x5A5C));
    {ind}      {{ uint32_t _cc = vm_read32(_p26+0x4);
    {ind}        for (uint32_t _k = 0; _k < 2 && _k < _cc; _k++) {{
    {ind}          uint32_t _b = _p26 + 8 + _k * 0x70;
    {ind}          fprintf(stderr, "[fmod-gch] f={addr} k=%u:", _k);
    {ind}          for (int _w = 0; _w < 28; _w++) fprintf(stderr, " %08x", vm_read32(_b + 4 * _w));
    {ind}          fprintf(stderr, "\n"); }}
    {ind}        fprintf(stderr, "[fmod-gout] f={addr}:");
    {ind}        for (int _w = 0; _w < 8; _w++) fprintf(stderr, " %08x", vm_read32(_p26 + 0x4880 + 4 * _w));
    {ind}        fprintf(stderr, "\n"); }} }}
    {ind}    if (_p30 >= 0x10000u && _p30 < 0x80000000u) {{
    {ind}      uint32_t _vb = _p30 + 0x20000u;
    {ind}      fprintf(stderr, "[fmod-g30] f={addr} acc8000: %08x %08x %08x %08x\n",
    {ind}        vm_read32(_vb+0x8000), vm_read32(_vb+0x8004), vm_read32(_vb+0x8008), vm_read32(_vb+0x800C));
    {ind}      for (uint32_t _k = 0; _k < 4; _k++) {{
    {ind}        uint32_t _r0 = _vb + 0x6C64u + _k * 0x30u;
    {ind}        fprintf(stderr, "[fmod-gvr] f={addr} vr%u-%u:", 2*_k, 2*_k+1);
    {ind}        for (int _w = 0; _w < 12; _w++) fprintf(stderr, " %08x", vm_read32(_r0 + 4 * _w));
    {ind}        fprintf(stderr, "\n"); }} }}
    {ind}    if (_p24 >= 0x10000u && _p24 < 0x80000000u) {{
    {ind}      fprintf(stderr, "[fmod-g24] f={addr}: %08x %08x %08x %08x\n",
    {ind}        vm_read32(_p24+0x0), vm_read32(_p24+0x20), vm_read32(_p24+0x40), vm_read32(_p24+0x44)); }}
    {ind}  }} }} _gs_n++; }}
    {ind}/* ia3-feedprobe v8: TOC-based global audio-state dump (works in menu, no r26 needed), env-gated */"""
)

E62_PROBE_T = (
    r"""{ind}{{ static unsigned _e62 = 0;
    {ind}  if (_e62 < 2 || (_e62 % 1000000) == 0)
    {ind}    fprintf(stderr, "[fmod-e62] hit n=%u r3=%08x r26=%08x r28=%08x\n", _e62,
    {ind}      (uint32_t)ctx->gpr[3], (uint32_t)ctx->gpr[26], (uint32_t)ctx->gpr[28]);
    {ind}  _e62++; }}
    {ind}/* ia3-feedprobe v8.1: unconditional 62A8E0 call counter — resolves the 4FF310-gate paradox */"""
)
ENTRY_PROBE_T = (
    "{ind}{{ static unsigned _fp_n = 0; "
    "if (_fp_n < 40 || (_fp_n % 200) == 0) "
    "fprintf(stderr, \"[fmod-probe] f={addr} r3=%u r4=%u r5=%u r6=%u\\n\", "
    "(uint32_t)ctx->gpr[3], (uint32_t)ctx->gpr[4], "
    "(uint32_t)ctx->gpr[5], (uint32_t)ctx->gpr[6]); "
    "_fp_n++; }} "
    "/* ia3-feedprobe v4/v5: FMOD family entry probe (r3-r6, ABI capture), env-gated */"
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
    # (regex, tmpl, after) — after=False: вставка ПЕРЕД строкой (call-sites),
    # after=True: ПОСЛЕ строки определения (entry-зонды, внутрь тела).
    patches = [(ANCHOR_RE, PROBE_TMPL, False), (IMA_RE, IMA_TMPL, False)]
    for addr in FMOD_FUNCS:
        tmpl = (
            STATE_PROBE_T.replace("{addr}", addr)
            if addr in STATE_FUNCS
            else ENTRY_PROBE_T.replace("{addr}", addr)
        )
        patches.append((
            re.compile(ENTRY_RE_T.format(addr=addr), re.M),
            tmpl,
            True,
        ))
        if addr == FORCE_FUNC:
            patches.append((
                re.compile(ENTRY_RE_T.format(addr=addr), re.M),
                FORCE_PROBE_T.replace("{addr}", addr),
                True,
            ))
        if addr in STATE_FUNCS:
            # ф17u3 probe v8: TOC-based global dump — работает и в меню
            # (62A8E0 не вызывается, но 507AA0/5133A0 живут).
            patches.append((
                re.compile(ENTRY_RE_T.format(addr=addr), re.M),
                GLOBAL_PROBE_T.replace("{addr}", addr),
                True,
            ))
        if addr == "0062A8E0":
            # ф17w: безусловный счётчик вызовов — разрешить парадокс гейта
            # (4FF310 возвращает 1, но зонды 62A8E0 молчат).
            patches.append((
                re.compile(ENTRY_RE_T.format(addr=addr), re.M),
                E62_PROBE_T,
                True,
            ))
    for regex, tmpl, after in patches:
        matches = list(regex.finditer(text))
        if not matches:
            continue
        out = []
        last = 0
        for mm in matches:
            out.append(text[last:mm.start()])
            if after:
                out.append(mm.group(0) + "\n")
                out.append(tmpl.format(ind=mm.group("ind")))
            else:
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
