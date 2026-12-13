"""Аудит аудио-пути guest'а (B-022, раунд 20).

Сгенерированный лифтёром C использует func_XXXXXXXX(ctx) с адресом функции в
имени, а адрес порта 0 (0x58000000) и его счётчика (0x58100000) входят в код
как константы. Этот скрипт:
  1) находит в generated-C функции, упоминающие заданные EA (писатели порта),
     и захватывает их тела (до следующей функции),
  2) вычисляет адреса и границы (до следующей функции по всему дереву C),
  3) дизассемблирует диапазоны из дешифрованного ELF пин-дизасмом
     (ps3recomp tools/ppu_disasm.py),
  4) считает гистограмму мнемоник писателей и их прямых вызовов (1 уровень —
     математика DSP обычно в callee),
  5) пишет JSON-отчёт (гистограммы + дизасм тел) и печатает сводку.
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


def find_writers(recomp_dir: Path, eas: list[int]):
    """{name: {'eas': [hex...], 'body': str}} для функций, трогающих EA-страницы."""
    writers: dict[str, dict] = {}
    pages = [ea & ~0xFFFFF for ea in eas]
    for f in sorted(recomp_dir.rglob('*.c')) + sorted(recomp_dir.rglob('*.cpp')):
        try:
            text = f.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        # позиции всех определений функций в файле
        decl = (r'(?:static\s+)?(?:void|int|s32|u32|s64|u64|bool|float|double)\s+'
                r'func_{}\s*\(\s*ppu_context')
        defs = []
        for m in FUNC_RE.finditer(text):
            window = text[max(0, m.start() - 80):m.start() + 120]
            if re.search(decl.format(m.group(1)), window):
                defs.append((m.start(), 'func_' + m.group(1).upper()))
        defs.sort()
        for i, (pos, name) in enumerate(defs):
            end = defs[i + 1][0] if i + 1 < len(defs) else min(len(text), pos + 60000)
            body = text[pos:end]
            found = []
            for hm in EA_RE.finditer(body):
                val = int(hm.group(0), 16)
                if (val & ~0xFFFFF) in pages and val not in found:
                    found.append(val)
            if not found and any(tok in body for tok in AUDIO_TOKENS):
                found = [-1]   # addis-форма: точный EA неизвестен, но функция аудио
            if found and name not in writers:
                writers[name] = {'eas': [hex(v) if v >= 0 else 'addis' for v in found], 'body': body}
    return writers


def iter_c_sources(recomp_root: Path) -> list[Path]:
    """generated-C лифтера — это *.cpp (ppu/), не *.c; *.c тоже берём."""
    files = sorted(set(recomp_root.rglob('*.c')) | set(recomp_root.rglob('*.cpp')))
    return files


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

    segs = load_elf_segments(Path(args.elf))
    all_addrs = sorted({int(m.group(1), 16)
                        for f in iter_c_sources(recomp_root)
                        for m in FUNC_RE.finditer(f.read_text(encoding='utf-8', errors='replace'))})
    nxt_map = {a: min([b for b in all_addrs if b > a] or [a + 0x1000]) for a in all_addrs}
    bounds = load_function_bounds(Path(args.functions_json)) if args.functions_json else {}

    hist: Counter = Counter()
    callee_hist: Counter = Counter()
    per_func: dict[str, Counter] = {}
    disasm_out: dict[str, list] = {}
    for name, info in sorted(writers.items()):
        addr = int(name[5:], 16)
        size = bounds.get(addr) or nxt_map.get(addr, addr + 0x1000)
        size -= addr
        fc, lines = disasm_census(segs, addr, size, disasm.decode)
        per_func[name] = fc
        hist.update(fc)
        disasm_out[name] = [f'{a:08X} {mn}' for a, mn in lines[:args.max_disasm_lines]]
        # прямые вызовы из тела (1 уровень)
        for cm in CALL_RE.finditer(info['body']):
            cn = 'func_' + cm.group(1).upper()
            if cn in writers:
                continue
            ca = int(cm.group(1), 16)
            csize = nxt_map.get(ca, ca + 0x1000) - ca
            cfc, _ = disasm_census(segs, ca, csize, disasm.decode, cap_bytes=0x4000)
            callee_hist.update(cfc)
            per_func[cn + ' (callee)'] = cfc

    report = {
        'scan': {'files': nfiles, 'func_defs': ndefs,
                 'top_0x58_literals': dict(lit.most_common(20))},
        'writers': {k: v['eas'] for k, v in writers.items()},
        'bounds_source': 'functions.json' if bounds else 'c-next-addr',
        'histogram': dict(hist.most_common()),
        'callee_histogram': dict(callee_hist.most_common()),
        'per_function': {k: dict(v.most_common()) for k, v in per_func.items()},
        'disasm_head': disasm_out,
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                              encoding='utf-8')

    print(f'Писатели ({len(writers)}):')
    for name, info in sorted(writers.items()):
        print(f'  {name}  ea={info["eas"]}')
    print('\nГистограмма писателей (top-30):')
    for mn, cnt in hist.most_common(30):
        print(f'  {mn:<14} {cnt}')
    if callee_hist:
        print('\nГистограмма callees (top-30):')
        for mn, cnt in callee_hist.most_common(30):
            print(f'  {mn:<14} {cnt}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
