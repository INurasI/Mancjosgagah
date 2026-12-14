"""Аудит аудио-пути guest'а (B-022, раунды 20-21).

Сгенерированный лифтёром C использует func_XXXXXXXX(ctx) с адресом функции в
имени. Этот скрипт:
  1) находит в generated-C функции, упоминающие EA порта 0 (0x58000000) и его
     счётчика (0x58100000) — «писатели» (литералы или addis-форма 22528<<16),
  2) строит ричабл-сет вызовов от писателей (call-рёбра CALL_RE, 3 уровня),
  3) считает FP-census по ВСЕМ функциям generated-C (ppu_fmadd_core /
     ppu_fp_single / ppu_frsp / ppu_f2i* / vmx_*fp / mullw-паттерн) — декодер
     порт не пишет, поэтому ищем его по плотности FP-операций и достижимости,
  4) дизассемблирует писателей и топ FP-dense функций из дешифрованного ELF
     пин-дизасмом (ps3recomp tools/ppu_disasm.py), границы из functions.json,
  5) пишет JSON-отчёт и печатает сводку.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path

FUNC_RE = re.compile(r'\bfunc_([0-9A-Fa-f]{8})\s*\(')
CALL_RE = re.compile(r'\bfunc_([0-9A-Fa-f]{8})\s*\(\s*ctx\s*\)')
EA_RE = re.compile(r'0[xX][0-9A-Fa-f]{8}')
# Константы, которыми base 0x58000000/0x58100000 может выглядеть в C лифтера:
# буквальный EA, верхняя половина addis (0x5800/0x5810 = 22528/22544) и её
# десятичная форма. Линия считается «аудио», если совпал любой токен.
AUDIO_TOKENS = ('0x5800', '0x5810', '22528', '22544', '0x58000000', '0x58100000')

DECL_RE = re.compile(
    r'(?:static\s+)?(?:void|int|s32|u32|s64|u64|bool|float|double)\s+'
    r'func_([0-9A-Fa-f]{8})\s*\(\s*ppu_context')

# FP-census паттерны по C-тексту (помощники лифтёра — inline-эмиссии в census
# не видны, поэтому топ функций дополнительно дизассемблируется из ELF).
FP_PATTERNS = {
    'fma': re.compile(r'ppu_fmadd_core'),
    'fps': re.compile(r'ppu_fp_single'),
    'frsp': re.compile(r'ppu_frsp'),
    'f2i': re.compile(r'ppu_f2i(?:32|64)'),
    'vmxfp': re.compile(r'vmx_(?:vaddfp|vsubfp|vmaxfp|vminfp|vmaddfp|vnmsubfp|'
                        r'vrefp|vrsqrtefp|vexptefp|vlogefp|vrfin|vrfiz|vrfip|'
                        r'vrfim|vcfsx|vctuxs|vctsxs|vcfux)'),
    'mul32': re.compile(r'\(int64_t\)\(int32_t\)ctx->gpr\[\d+\] \* '
                        r'\(int64_t\)\(int32_t\)ctx->gpr\[\d+\]'),
}

FP_LINE_RE = re.compile(
    r'ppu_fmadd_core|ppu_fp_single|ppu_frsp|ppu_f2i(?:32|64)|'
    r'vmx_(?:vaddfp|vsubfp|vmaxfp|vminfp|vmaddfp|vnmsubfp|vrefp|vrsqrtefp|'
    r'vexptefp|vlogefp|vrfin|vrfiz|vrfip|vrfim|vcfsx|vctuxs|vctsxs|vcfux)|'
    r'\(int64_t\)\(int32_t\)ctx->gpr\[\d+\] \* ')


def iter_functions(text: str):
    """Yield (name, body) по всем определениям func_XXXXXXXX(ppu_context*)."""
    defs = []
    for m in DECL_RE.finditer(text):
        defs.append((m.start(), 'func_' + m.group(1).upper()))
    defs.sort()
    for i, (pos, name) in enumerate(defs):
        end = defs[i + 1][0] if i + 1 < len(defs) else min(len(text), pos + 60000)
        yield name, text[pos:end]


def iter_c_sources(recomp_root: Path) -> list[Path]:
    """generated-C лифтера — это *.cpp (ppu/), не *.c; *.c тоже берём."""
    return sorted(set(recomp_root.rglob('*.c')) | set(recomp_root.rglob('*.cpp')))


def scan_stats(recomp_root: Path) -> tuple[int, int, Counter]:
    """Сколько файлов/определений функций и какие 0x58xxxxxx-литералы вообще
    есть в generated-C — нужно, чтобы понять, тот ли адрес порта мы ищем."""
    files = iter_c_sources(recomp_root)
    ndefs = 0
    lit: Counter = Counter()
    for p in files:
        try:
            t = p.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        ndefs += len(FUNC_RE.findall(t))
        for m in re.finditer(r'0[xX]58[0-9A-Fa-f]{6}', t):
            lit['0x' + m.group(0)[2:].lower()] += 1
    return len(files), ndefs, lit


def fp_census(recomp_root: Path, writer_names: set[str], keep_fp_min: int = 30):
    """Стриминговый проход по generated-C:
    возвращает (census, edges, bodies, module_of) где
      census: {name: {'ins': N, 'fma': .., ...}} — все функции;
      edges: {caller: set(callee)} — все call-рёбра (для BFS и реверса);
      bodies: тела писателей + всех функций с fp_total >= keep_fp_min;
      module_of: {name: module_slug} (модуль = каталог modules/<slug>).
    """
    census: dict[str, dict] = {}
    edges: dict[str, set] = {}
    bodies: dict[str, str] = {}
    module_of: dict[str, str] = {}
    for f in iter_c_sources(recomp_root):
        try:
            text = f.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        parts = f.parts
        slug = ''
        if 'modules' in parts:
            i = parts.index('modules')
            if i + 1 < len(parts):
                slug = parts[i + 1]
        for name, body in iter_functions(text):
            c = census.get(name)
            if c is None:
                c = census[name] = {'ins': 0, 'fma': 0, 'fps': 0, 'frsp': 0,
                                    'f2i': 0, 'vmxfp': 0, 'mul32': 0}
            module_of.setdefault(name, slug)
            c['ins'] += body.count('\n')
            for key, rx in FP_PATTERNS.items():
                c[key] += len(rx.findall(body))
            callees = edges.setdefault(name, set())
            for cm in CALL_RE.finditer(body):
                callees.add('func_' + cm.group(1).upper())
            if name in writer_names or sum(c[k] for k in ('fma', 'fps', 'frsp',
                                                          'f2i', 'vmxfp', 'mul32')) >= keep_fp_min:
                bodies[name] = body
    return census, edges, bodies, module_of


def reachable(edges: dict[str, set], roots: set[str], levels: int = 3) -> set[str]:
    seen = set(roots)
    frontier = set(roots)
    for _ in range(levels):
        nxt = set()
        for n in frontier:
            nxt |= edges.get(n, set())
        nxt -= seen
        seen |= nxt
        frontier = nxt
        if not frontier:
            break
    return seen


def load_elf_segments(elf_path: Path) -> list[tuple[int, int, bytes]]:
    data = elf_path.read_bytes()
    if data[:4] != b'\x7fELF':
        raise SystemExit(f'{elf_path}: не ELF')
    if data[4] != 2 or data[5] != 2:
        raise SystemExit('ожидается ELF64 big-endian')
    e_phoff = struct.unpack_from('>Q', data, 0x20)[0]
    e_phentsize = struct.unpack_from('>H', data, 0x36)[0]
    e_phnum = struct.unpack_from('>H', data, 0x38)[0]
    segs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if struct.unpack_from('>I', data, off)[0] != 1:  # PT_LOAD
            continue
        p_offset = struct.unpack_from('>Q', data, off + 0x08)[0]
        p_vaddr = struct.unpack_from('>Q', data, off + 0x10)[0]
        p_filesz = struct.unpack_from('>Q', data, off + 0x20)[0]
        segs.append((p_vaddr, p_filesz, data[p_offset:p_offset + p_filesz]))
    return segs


def read_code(segs, addr: int, size: int) -> bytes:
    out = bytearray()
    pos, end = addr, addr + size
    while pos < end:
        for va, filesz, raw in segs:
            if va <= pos < va + filesz:
                take = min(filesz - (pos - va), end - pos)
                out += raw[pos - va:pos - va + take]
                pos += take
                break
        else:
            out += b'\0' * 4
            pos += 4
    return bytes(out)


def disasm_census(segs, addr: int, size: int, decode, cap_bytes=0x8000):
    code = read_code(segs, addr, min(size, cap_bytes))
    fc: Counter = Counter()
    lines = []
    for off in range(0, len(code) - 3, 4):
        insn = struct.unpack_from('>I', code, off)[0]
        try:
            ins = decode(insn, addr + off)
            mn = getattr(ins, 'mnemonic', str(ins))
        except Exception:
            mn = '.word'
        fc[mn] += 1
        lines.append((addr + off, mn))
    return fc, lines


def probe_float_region(segs, addr: int, nbytes: int = 0x1000) -> dict:
    """Данные-vs-код: если окно — таблица float-констант (FMOD/Vorbis), почти
    все BE-слова декодируются в конечные float'ы разумного диапазона; в коде
    таких слов мало."""
    code = read_code(segs, addr, nbytes)
    n = len(code) // 4
    finite = sane = zero = 0
    vals = []
    for i in range(n):
        (f,) = struct.unpack_from('>f', code, i * 4)
        if f == f and f not in (float('inf'), float('-inf')):
            finite += 1
            if 1e-4 <= abs(f) <= 64.0:
                sane += 1
                vals.append(f)
            elif f == 0.0:
                zero += 1
    return {'words': n, 'finite_pct': round(100.0 * finite / max(n, 1), 1),
            'sane_pct': round(100.0 * sane / max(n, 1), 1),
            'zero_pct': round(100.0 * zero / max(n, 1), 1),
            'sample': [round(v, 5) for v in vals[:8]]}


def reverse_callers(edges: dict[str, set], target: str) -> list[str]:
    return sorted(c for c, callees in edges.items() if target in callees)


def fp_lines_from_body(body: str, max_lines: int = 12, width: int = 150) -> list[str]:
    """FP-содержащие строки тела (для ручного аудита lowering'а)."""
    out = []
    for line in body.splitlines():
        s = line.strip()
        if FP_LINE_RE.search(s):
            out.append(s[:width])
            if len(out) >= max_lines:
                break
    return out


def load_function_bounds(json_path: Path) -> dict[int, int]:
    """{start: end} из loader/*.functions.json ([{start,end,toc,opd}])."""
    bounds: dict[int, int] = {}
    try:
        rows = json.loads(json_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return bounds
    for row in rows:
        try:
            s = int(str(row.get('start')), 16)
            e = int(str(row.get('end')), 16)
        except (TypeError, ValueError):
            continue
        if e > s:
            bounds[s] = e
    return bounds


def find_writers(recomp_root: Path, eas: list[int]):
    """{name: {'eas': [hex...], 'body': str}} для функций, трогающих EA-страницы."""
    writers: dict[str, dict] = {}
    pages = [ea & ~0xFFFFF for ea in eas]
    for f in iter_c_sources(recomp_root):
        try:
            text = f.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        for name, body in iter_functions(text):
            found = []
            for hm in EA_RE.finditer(body):
                val = int(hm.group(0), 16)
                if (val & ~0xFFFFF) in pages and val not in found:
                    found.append(val)
            if not found and any(tok in body for tok in AUDIO_TOKENS):
                found = [-1]   # addis-форма: точный EA неизвестен, но функция аудио
            if found and name not in writers:
                writers[name] = {'eas': [hex(v) if v >= 0 else 'addis' for v in found],
                                 'body': body}
    return writers


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--dir', default='recompiled', help='каталог сгенерированного C')
    p.add_argument('--elf', required=True, help='дешифрованный EBOOT ELF')
    p.add_argument('--ea', action='append', default=[],
                   help='EA порта (повторяемо); по умолчанию 0x58000000 и 0x58100000')
    p.add_argument('--disasm-tool', default='', help='каталог tools пина ps3recomp')
    p.add_argument('--out', default='audio-func-audit.json', help='полный JSON-отчёт')
    p.add_argument('--functions-json', default='',
                   help='loader/EBOOT.functions.json (точные границы функций)')
    p.add_argument('--max-disasm-lines', type=int, default=24,
                   help='строк дизасма на функцию в JSON-отчёте')
    p.add_argument('--orig-disasm', default='',
                   help='EA функций через запятую: полный PPC-листинг в orig_ppc.txt')
    p.add_argument('--orig-disasm-out', default='writers_c/orig_ppc.txt',
                   help='куда писать полный PPC-листинг')
    args = p.parse_args(argv)

    tool_dir = Path(args.disasm_tool) if args.disasm_tool else Path(__file__).parent
    sys.path.insert(0, str(tool_dir))
    import ppu_disasm as disasm

    eas = [int(x, 0) for x in args.ea] or [0x58000000, 0x58100000]
    recomp_root = Path(args.dir)
    nfiles, ndefs, lit = scan_stats(recomp_root)
    top_lit = ', '.join(f'{k}x{v}' for k, v in lit.most_common(10)) or 'нет'
    print(f'[audit] files={nfiles} func_defs={ndefs} top_0x58_literals=[{top_lit}]',
          flush=True)
    writers = find_writers(recomp_root, eas)
    if not writers:
        print(f'Писатели EA {[hex(e) for e in eas]} не найдены — проверьте '
              f'generated-C, статистика выше', file=sys.stderr)
        return 2

    # FP-census всех функций + call-рёбра + ричабл-сет аудио-кластера
    wnames = set(writers)
    census, edges, bodies, module_of = fp_census(recomp_root, wnames)
    aud_set = reachable(edges, wnames, levels=3)
    print(f'[audit] writers={len(wnames)} reachable3={len(aud_set)} '
          f'census_funcs={len(census)}', flush=True)

    segs = load_elf_segments(Path(args.elf))
    bounds = load_function_bounds(Path(args.functions_json)) if args.functions_json else {}

    # гистограмма писателей (как в r20) + дизасм топ FP-dense НЕ-писателей
    hist: Counter = Counter()
    for name in sorted(wnames):
        addr = int(name[5:], 16)
        size = (bounds.get(addr) or addr + 0x1000) - addr
        fc, _ = disasm_census(segs, addr, size, disasm.decode)
        hist.update(fc)

    def fp_total(name: str) -> int:
        c = census.get(name)
        return sum(c[k] for k in ('fma', 'fps', 'frsp', 'f2i', 'vmxfp', 'mul32')) if c else 0

    nonwriters = [n for n in census if n not in wnames]
    top_fp = sorted(nonwriters, key=fp_total, reverse=True)[:10]
    dism: dict[str, Counter] = {}
    for name in top_fp:
        addr = int(name[5:], 16)
        size = (bounds.get(addr) or addr + 0x1000) - addr
        fc, _ = disasm_census(segs, addr, size, disasm.decode)
        dism[name] = fc

    # 660B64-подобные гиганты: проба float-данных по 4КБ-окнам их диапазона.
    # extent = max(OPD-конец, оценка по числу строк C: строка ≈ 1 инструкция)
    top_writers_by_ins = sorted(wnames, key=lambda n: census.get(n, {}).get('ins', 0),
                                reverse=True)[:2]
    probes: dict[str, dict] = {}
    for name in top_writers_by_ins:
        addr = int(name[5:], 16)
        opd_end = bounds.get(addr) or addr
        ins_est = census.get(name, {}).get('ins', 0) * 4
        end = max(opd_end, addr + min(ins_est, 0x40000), addr + 0x4000)
        extent = end - addr
        wins = []
        for off in range(0, min(extent, 0x20000), 0x1000):
            wins.append({'off': hex(off), **probe_float_region(segs, addr + off)})
        probes[name] = {'extent_hint': hex(extent), 'opd_end': hex(opd_end),
                        'ins_est': ins_est, 'windows': wins}
    # контроль: реальные кодовые функции (топ FP не-писатели) — туда же
    for name in top_fp[:2]:
        addr = int(name[5:], 16)
        probes[name] = {'window0': probe_float_region(segs, addr)}

    # реверс-рёбра: кто вызывает гигантов-писателей и декодеров-кандидатов
    callers_of = {n: reverse_callers(edges, n) for n in top_writers_by_ins}

    # C-сниппеты декодеров-кандидатов: скалярный FP-профиль (мало vmx) у не-писателей
    scalar_cands = [n for n in nonwriters
                    if census[n]['vmxfp'] < 10 and fp_total(n) >= 25]
    scalar_cands = sorted(scalar_cands, key=fp_total, reverse=True)[:4]
    snippets = {n: fp_lines_from_body(bodies[n]) for n in scalar_cands if n in bodies}
    for n in scalar_cands:
        callers_of[n] = reverse_callers(edges, n)

    mods: Counter = Counter(module_of.get(n, '?') for n in census)
    report = {
        'scan': {'files': nfiles, 'func_defs': ndefs,
                 'top_0x58_literals': dict(lit.most_common(20)),
                 'modules': dict(mods.most_common())},
        'writers': {k: v['eas'] for k, v in writers.items()},
        'bounds_source': 'functions.json' if bounds else 'c-next-addr',
        'reachable3': len(aud_set),
        'histogram': dict(hist.most_common()),
        'fp_census_top': [
            {'name': n, 'mod': module_of.get(n, '?'), **census[n],
             'reach': n in aud_set and n not in wnames}
            for n in sorted(census, key=fp_total, reverse=True)[:40]
        ],
        'fp_disasm_top': {n: dict(fc.most_common()) for n, fc in dism.items()},
        'probes': probes,
        'callers_of': callers_of,
        'fp_snippets': snippets,
        'scalar_candidates': scalar_cands,
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                              encoding='utf-8')

    # Полный PPC-листинг заданных функций (для ручного сверки с lifted-C).
    if args.orig_disasm:
        out_path = Path(args.orig_disasm_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open('w', encoding='utf-8') as f:
            for ea_s in args.orig_disasm.split(','):
                addr = int(ea_s, 0)
                b = bounds.get(addr)
                end = b if b else addr + 0x4000
                size = min(end - addr, 0x40000)
                f.write(f"/* ===== orig PPC {addr:08X}..{addr + size:08X} "
                        f"(bounds={'functions.json' if b else 'fallback 0x4000'}) ===== */\n")
                code = read_code(segs, addr, size)
                for off in range(0, len(code) - 3, 4):
                    insn = struct.unpack_from('>I', code, off)[0]
                    try:
                        ins = disasm.decode(insn, addr + off)
                        f.write(str(ins) + '\n')
                    except Exception:
                        f.write(f"{addr + off:08X}:  {insn:08x}  .word\n")
        print(f'[audit] orig PPC disasm -> {out_path} '
              f'({len(args.orig_disasm.split(","))} функций)', flush=True)

    print(f'Писатели ({len(wnames)}), ричабл-3={len(aud_set)}:')
    for name in sorted(wnames):
        print(f'  {name}  ea={writers[name]["eas"]}')
    print('\nFP-census топ-20 (декодер ищем здесь):')
    for n in sorted(census, key=fp_total, reverse=True)[:20]:
        c = census[n]
        print(f'  {n}  ins={c["ins"]} fma={c["fma"]} fps={c["fps"]} frsp={c["frsp"]} '
              f'f2i={c["f2i"]} vmxfp={c["vmxfp"]} mul32={c["mul32"]} '
              f'{"reach" if n in aud_set else "-"}')
    print('\nДизасм-гистограммы топ-FP не-писателей:')
    for n, fc in dism.items():
        print(f'  {n}: ' + ' '.join(f'{k}={v}' for k, v in fc.most_common(14)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
