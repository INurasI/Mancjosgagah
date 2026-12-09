"""Fail-closed data-word classification for the pinned ppu_lifter.

The strict Stage 2 gate counts every ``/* TODO:`` the lifter emits. Analysis of
the real Recomp run 48350480632 shows that nearly all of the 15,556 TODO words
are data (jump tables, float constants, pointers) that the OPD-derived function
ranges happen to cover: identical words repeated hundreds of times, ISA-illegal
primary opcodes (0, 1, 5, 6, 9, 22, 56-62 minus DS-form), and Capstone-unknown
encodings. A working retail game can never execute such a word - the PPU would
fault - so a data word is data by definition.

This module instruments the pinned lifter at its single TODO emission point:
when the raw word is provably not a Cell-PPU instruction the lifter now emits a
``/* ppu-data primary=0xNN */`` comment instead of a TODO.  The decision
requires agreement of two independent oracles:

  1. the RPCS3 PPU decoder table (tools/ppu_isa_table.py, replicated 1:1) -
     the reference Cell-PPU instruction set;
  2. Capstone 5.0.7 PPC64 - a second, independently implemented decoder.

If Capstone is unavailable the classification is disabled entirely (words stay
TODO), so a degraded environment can never silently skip code.  Words that
Capstone still recognizes but whose Cell-PPU validity is uncertain (PPC v2.05+
user-mode additions such as cmpb/isel/popcntb/fre/frin*) are always kept TODO
and published for research; only the curated NON_PPU_CAPSTONE_MNEMONICS set
(VSX, POWER10, privileged/server families) is classified as data.

The instrumentation changes comment text only.  Reports keep publishing opcode
families and counts, never raw words or addresses.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from ppu_isa_table import (
    NON_PPU_CAPSTONE_MNEMONICS,
    RPCS3_TABLE_COMMIT,
    STRICT_SC_WORDS,
    _TABLE_SPEC,
)

TODO_LINE_INSTRUMENTED = (
    'return f"/* TODO: {mn} {insn.operands} '
    '[addr=0x{insn.addr:08X} raw=0x{(insn.raw or 0):08X}] */;"'
)
DATA_MARKER = "_PPU_DATA_WORD_CLASSIFICATION_INSTALLED"
CLASS_ANCHOR = "\nclass PPULifter:"
# The pinned TODO point sits at 8-space indent inside PPULifter._translate_op;
# the anchor must carry that indent or the replacement lands double-indented.
TODO_ANCHOR_LINE = "        " + TODO_LINE_INSTRUMENTED

# sha256 of tools/ppu_lifter.py from the pinned ps3recomp checkout
# e85647a33ce5f9391788f0e3f52ab395a7fe6a89 right after
# recompile_game.instrument_lifter_todo_encodings() applied its comment-only
# diagnostic patch. Refuses any other revision, mirroring tools/hle_overlays.py.
EXPECTED_INSTRUMENTED_SHA256 = "8342b7c7f2e385f9ad5273c9a9010fbf3845f2cecf5f866ab05cde0d7c520fa4"

_HELPER_TEMPLATE = '''# --- ppu-data-word classification (tools/ppu_data_words.py; RPCS3 {commit}) ---
{marker} = True
_PPU_TABLE_SPEC = {spec}
_PPU_NON_PPU_MNEMONICS = {non_ppu}
_PPU_STRICT_SC_WORDS = {strict_sc}
_PPU_CAPSTONE_READY = [False]
_PPU_CAPSTONE_DECODER = [None]


def _ppu_decode_key(inst):
    return ((inst >> 26) | (inst << 6)) & 0x1FFFF


def _ppu_build_decode_table():
    table = {{}}
    for main_op, count, sh, entries in _PPU_TABLE_SPEC:
        if 0 <= sh < 11:
            for value, name, magn in entries:
                for i in range(1 << (magn + 11 - sh - count)):
                    for j in range(1 << sh):
                        k = (((i << (count - magn)) | value) << sh) | j
                        table[(k << 6) | main_op] = name
        else:
            for value, name, magn in entries:
                for i in range(1 << 11):
                    table[(i << 6) | value] = name
    return table


_PPU_TABLE = _ppu_build_decode_table()


def _ppu_capstone_available():
    if not _PPU_CAPSTONE_READY[0]:
        try:
            from capstone import Cs, CS_ARCH_PPC, CS_MODE_64, CS_MODE_BIG_ENDIAN
            _PPU_CAPSTONE_DECODER[0] = Cs(CS_ARCH_PPC, CS_MODE_64 | CS_MODE_BIG_ENDIAN)
            _PPU_CAPSTONE_READY[0] = True
        except Exception:
            _PPU_CAPSTONE_READY[0] = False
            _PPU_CAPSTONE_DECODER[0] = None
    return _PPU_CAPSTONE_READY[0]


def _ppu_capstone_mnemonic(raw):
    """Mnemonic for a word Capstone recognizes; None otherwise."""
    if not _PPU_CAPSTONE_READY[0]:
        return None
    try:
        decoded = next(_PPU_CAPSTONE_DECODER[0].disasm(
            int(raw).to_bytes(4, "big"), 0x100), None)
    except Exception:
        return None
    return decoded.mnemonic.lower() if decoded is not None else None


def _ppu_is_data_word(raw):
    """True when the word is provably not a Cell-PPU instruction.

    Requires the RPCS3 decoder table to reject the word AND the independent
    Capstone oracle to agree. Any Capstone-recognized mnemonic outside the
    curated non-PPU set keeps the word as a real unsupported instruction."""
    primary = (raw >> 26) & 0x3F
    strict_sc = primary == 0x11 and raw not in _PPU_STRICT_SC_WORDS
    name = None if strict_sc else _PPU_TABLE.get(_ppu_decode_key(raw))
    if name is not None:
        return False
    if not _ppu_capstone_available():
        return False
    mnemonic = _ppu_capstone_mnemonic(raw)
    if mnemonic is None:
        return True
    if mnemonic == "sc":
        return True
    return mnemonic in _PPU_NON_PPU_MNEMONICS
# --- end ppu-data-word classification ---
'''

TODO_LINE_DATA_AWARE = (
    "        if insn.raw is not None and _ppu_is_data_word(insn.raw):\n"
    '            return f"/* ppu-data primary=0x{(insn.raw >> 26) & 0x3F:02X} */;"\n'
    "        " + TODO_LINE_INSTRUMENTED
)


def _build_helper_source() -> str:
    return _HELPER_TEMPLATE.format(
        commit=RPCS3_TABLE_COMMIT,
        marker=DATA_MARKER,
        spec=repr(tuple(
            (main, count, sh, tuple((v, n, m) for v, n, m in entries))
            for main, count, sh, entries in _TABLE_SPEC
        )),
        non_ppu=repr(sorted(NON_PPU_CAPSTONE_MNEMONICS)),
        strict_sc=repr(sorted(STRICT_SC_WORDS)),
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def instrument_lifter_data_words(lifter_path: Path) -> None:
    """Classify data words at the lifter's TODO point (comment text only)."""
    try:
        source = lifter_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PpuDataWordsError(f"не удалось прочитать ppu_lifter.py для классификации данных: {exc}") from exc

    if DATA_MARKER in source:
        return
    if source.count(TODO_ANCHOR_LINE) != 1 or source.count(CLASS_ANCHOR) != 1:
        raise PpuDataWordsError(
            "закреплённый ppu_lifter.py не содержит единственную ожидаемую "
            "TODO-точку/место вставки для классификации data-слов")
    actual = _sha256(source)
    if actual != EXPECTED_INSTRUMENTED_SHA256:
        raise PpuDataWordsError(
            "закреплённый ppu_lifter.py изменился после инструментации диагностики: "
            f"sha256={actual}; классификация data-слов отказывается применяться "
            "к непроверенной ревизии")

    helper = _build_helper_source()
    updated = source.replace(CLASS_ANCHOR, "\n\n" + helper + CLASS_ANCHOR, 1)
    updated = updated.replace(TODO_ANCHOR_LINE, TODO_LINE_DATA_AWARE, 1)
    if updated.count("ppu-data primary") != 1:
        raise PpuDataWordsError(
            "классификация data-слов не смогла применить единственную замену TODO-точки")
    try:
        compile(updated, str(lifter_path), "exec")
        lifter_path.write_text(updated, encoding="utf-8")
    except (OSError, SyntaxError) as exc:
        raise PpuDataWordsError(f"не удалось установить классификацию data-слов: {exc}") from exc


class PpuDataWordsError(RuntimeError):
    """Data-word classification refused to apply (fail-closed)."""
