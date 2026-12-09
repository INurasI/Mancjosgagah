"""Unit-тесты инструментов (без игры, без сети). Запуск: pytest tools/test_tools.py -v"""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import iso_analyzer
import mega_download
import recomp_stats


def test_parse_mega_file_url():
    p = mega_download.parse_mega_url(
        "https://mega.nz/file/KgoUlabS#8_9KrxsvvZeORpbwDf0bAywd-I0RHBEMIek6w1ODh5c")
    assert p == {"kind": "file", "id": "KgoUlabS",
                 "key": "8_9KrxsvvZeORpbwDf0bAywd-I0RHBEMIek6w1ODh5c"}


def test_parse_mega_folder_url():
    p = mega_download.parse_mega_url("https://mega.nz/folder/ABC123#key456")
    assert p["kind"] == "folder" and p["id"] == "ABC123"


def test_parse_mega_bad_url():
    try:
        mega_download.parse_mega_url("https://example.com/file/x")
    except ValueError:
        return
    raise AssertionError("ожидался ValueError")


def _make_sfo(title_id: str = "BLES12345") -> bytes:
    keys = [("TITLE_ID", title_id), ("TITLE", "Ice Age 3")]
    key_blob, data_blob, entries = b"", b"", []
    for k, v in keys:
        k_off, v_off = len(key_blob), len(data_blob)
        key_blob += k.encode() + b"\x00"
        raw = v.encode() + b"\x00"
        data_blob += raw
        entries.append((k_off, 0x402, v_off, len(raw)))
    header = struct.pack("<IIIII", 0x46535000, 0x101, 0x14 + 0x10 * len(entries),
                         0x14 + 0x10 * len(entries) + len(key_blob), len(entries))
    table = b"".join(struct.pack("<IIII", *e) for e in entries)
    return header + table + key_blob + data_blob


def test_parse_param_sfo():
    sfo = iso_analyzer.parse_param_sfo(_make_sfo())
    assert sfo["TITLE_ID"] == "BLES12345"
    assert sfo["TITLE"] == "Ice Age 3"


def test_recomp_gate_pass_and_fail(tmp_path):
    (tmp_path / "EBOOT.functions.json").write_text(
        json.dumps({"total": 100, "lifted": 98}))
    stats = recomp_stats.collect(tmp_path)
    ok, _ = recomp_stats.gate(stats, 0.95)
    assert ok is True
    (tmp_path / "EBOOT.functions.json").write_text(
        json.dumps({"total": 100, "lifted": 50}))
    stats = recomp_stats.collect(tmp_path)
    ok, _ = recomp_stats.gate(stats, 0.95)
    assert ok is False


def test_recomp_gate_no_data(tmp_path):
    stats = recomp_stats.collect(tmp_path)
    ok, _ = recomp_stats.gate(stats, 0.95)
    assert ok is False
