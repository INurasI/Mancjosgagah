#!/usr/bin/env python3
"""Загрузчик игровых файлов с MEGA (публичные ссылки file/folder).

Методы по приоритету: MEGAcmd -> megapy -> прямой MEGA API (resume по Range).
Проверка размера и SHA-256, манифест manifest.json, повторный запуск не качает
уже проверенные файлы. Пароли/ключи — только из окружения (MEGA_EMAIL/MEGA_PASSWORD),
никогда не сохраняются в репозиторий.

Использование:
    python3 tools/mega_download.py --url <MEGA_URL> --out game/
    python3 tools/mega_download.py --url <MEGA_URL> --out game/ --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

MEGA_API = "https://g.api.mega.co.nz/cs"


def parse_mega_url(url: str) -> dict:
    """Разобрать публичную ссылку MEGA в {kind, id, key}."""
    url = url.strip()
    m = re.match(r"https?://mega\.nz/(file|folder)/([A-Za-z0-9_-]+)(?:#(.+))?$", url)
    if m:
        return {"kind": m.group(1), "id": m.group(2), "key": m.group(3) or ""}
    m = re.match(r"https?://mega\.nz/#!([A-Za-z0-9_-]+)!([A-Za-z0-9_-]+)", url)
    if m:
        return {"kind": "file", "id": m.group(1), "key": m.group(2)}
    m = re.match(r"https?://mega\.nz/#F!([A-Za-z0-9_-]+)!([A-Za-z0-9_-]+)", url)
    if m:
        return {"kind": "folder", "id": m.group(1), "key": m.group(2)}
    raise ValueError(f"Неподдерживаемая ссылка MEGA: {url!r} "
                     "(нужен формат mega.nz/file/... или mega.nz/folder/...)")


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def load_manifest(out: Path) -> dict:
    p = out / "manifest.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_manifest(out: Path, manifest: dict) -> None:
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def already_done(out: Path, manifest: dict, name: str, size: int | None) -> bool:
    """True, если файл уже скачан и проверен (не качать повторно)."""
    entry = manifest.get(name)
    f = out / name
    if not entry or not f.exists():
        return False
    if size is not None and f.stat().st_size != size:
        return False
    if entry.get("size") is not None and f.stat().st_size != entry["size"]:
        return False
    if entry.get("sha256") and sha256_file(f) != entry["sha256"]:
        return False
    return True


def download_via_megacmd(url: str, out: Path) -> bool:
    """Скачать через MEGAcmd (mega-get), если он установлен."""
    if not shutil.which("mega-get"):
        return False
    print("[mega] MEGAcmd найден, скачиваю через mega-get ...")
    r = subprocess.run(["mega-get", "-t", "4", url, str(out)],
                       capture_output=True, text=True)
    print(r.stdout[-2000:] if r.stdout else "")
    if r.returncode != 0:
        print(f"[mega] MEGAcmd завершился с кодом {r.returncode}: {r.stderr[-1000:]}",
              file=sys.stderr)
        return False
    return True


def download_via_megapy(url: str, out: Path) -> bool:
    """Скачать через pip-пакет megapy, если он установлен."""
    try:
        from mega import Mega  # type: ignore
    except ImportError:
        return False
    print("[mega] megapy найден, скачиваю ...")
    mega = Mega()
    email, password = os.environ.get("MEGA_EMAIL"), os.environ.get("MEGA_PASSWORD")
    if email and password:
        mega.login(email, password)
    node = mega.find(url)
    if node is None:
        print("[mega] megapy: файл по ссылке не найден", file=sys.stderr)
        return False
    mega.download(node, str(out))
    return True


def api_request(payload: dict) -> dict:
    data = json.dumps([payload]).encode()
    req = urllib.request.Request(MEGA_API, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode())
    if isinstance(body, list) and body:
        return body[0]
    raise RuntimeError(f"Пустой ответ MEGA API: {body!r}")


def download_via_api(parsed: dict, out: Path, manifest: dict) -> list[Path]:
    """Скачать через прямой MEGA API с resume (Range) и проверкой размера."""
    if parsed["kind"] != "file":
        raise RuntimeError("Прямой API поддерживает только file-ссылки; "
                           "для folder используйте MEGAcmd/megapy.")
    # Шаг 1: получить прямую ссылку на файл (g API: action 'g').
    resp = api_request({"a": "g", "g": 1, "p": parsed["id"]})
    if "e" in resp:
        raise RuntimeError(f"MEGA API: файл недоступен (код {resp['e']}). "
                           "Проверьте, что ссылка публичная и не отозвана.")
    direct = resp.get("g")
    if not direct:
        raise RuntimeError("MEGA API не вернул прямую ссылку на файл.")
    name = resp.get("at") and json.loads(resp["at"]).get("n") or "game.iso"
    size = resp.get("sz")
    print(f"[mega] API: файл {name!r}, размер {size} байт")
    dest = out / name
    if already_done(out, manifest, name, size):
        print(f"[mega] {name} уже скачан и проверен — пропускаю")
        return [dest]
    # Шаг 2: качаем с resume (Range от текущего размера).
    have = dest.stat().st_size if dest.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    req = urllib.request.Request(direct, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as resp_http:
        mode = "ab" if (have and resp_http.status == 206) else "wb"
        if mode == "wb":
            have = 0
        with open(dest, mode) as f:
            shutil.copyfileobj(resp_http, f, length=1 << 20)
    if size is not None and dest.stat().st_size != size:
        raise RuntimeError(f"Размер не совпал: скачано {dest.stat().st_size}, "
                           f"ожидалось {size}. Повторите запуск (resume).")
    digest = sha256_file(dest)
    manifest[name] = {"size": dest.stat().st_size, "sha256": digest,
                      "mega_id": parsed["id"]}
    save_manifest(out, manifest)
    print(f"[mega] Готово: {dest} ({dest.stat().st_size} байт, sha256={digest})")
    return [dest]


def main() -> int:
    ap = argparse.ArgumentParser(description="Скачать ISO игры с MEGA")
    ap.add_argument("--url", default=os.environ.get("MEGA_LINK", ""),
                    help="Публичная ссылка MEGA (или env MEGA_LINK)")
    ap.add_argument("--out", default="game", help="Папка назначения")
    ap.add_argument("--dry-run", action="store_true",
                    help="Только проверить ссылку, ничего не качать")
    args = ap.parse_args()
    if not args.url:
        print("Ошибка: не указана ссылка MEGA (--url или env MEGA_LINK)", file=sys.stderr)
        return 2
    try:
        parsed = parse_mega_url(args.url)
    except ValueError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2
    print(f"[mega] Ссылка: kind={parsed['kind']}, id={parsed['id']}, key={'есть' if parsed['key'] else 'нет'}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        print("[mega] dry-run: ссылка распознана, скачивание пропущено")
        return 0
    manifest = load_manifest(out)
    # MEGAcmd / megapy сами разбираются с file и folder; API — только file.
    if download_via_megacmd(args.url, out) or download_via_megapy(args.url, out):
        # Обновить манифест по факту скачанных файлов.
        for f in sorted(out.iterdir()):
            if f.is_file() and f.name != "manifest.json" and f.name not in manifest:
                manifest[f.name] = {"size": f.stat().st_size, "sha256": sha256_file(f)}
        save_manifest(out, manifest)
        print(f"[mega] Скачивание завершено в {out}")
        return 0
    try:
        download_via_api(parsed, out, manifest)
    except Exception as e:  # noqa: BLE001 — печатаем конкретную причину
        print(f"[mega] Ошибка скачивания: {e}", file=sys.stderr)
        print("[mega] Альтернатива: установите MEGAcmd или pip install megapy, "
              "либо авторизованный доступ через MEGA_EMAIL/MEGA_PASSWORD (GitHub Secrets).",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
