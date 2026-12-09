# Загрузка игровых файлов с MEGA

## Ссылка по умолчанию
`config/game.json` → `mega_url` (публичная ссылка пользователя, не секрет).
Переопределение: input workflow `mega_url` или GitHub Secret `MEGA_LINK`.
Пароли и приватные ключи в репозитории не хранятся.

## Как работает `tools/mega_download.py`
1. Парсит `mega.nz/file/<id>#<key>` и `mega.nz/folder/<id>#<key>` (и `mega.nz/#!...`).
2. Приоритет методов: **MEGAcmd** (`mega-get`, если установлен) → **megapy** (pip-пакет
   `megapy`, если установлен) → **прямой MEGA API** (без зависимостей, с resume по Range).
3. Resume: докачка через `Range` + проверка размера; повторный запуск не скачивает
   уже проверенные файлы (манифест `manifest.json` с SHA-256).
4. Проверка: размер + SHA-256 (если известен из API/манифеста), диагностический лог в stdout.
5. Кэш между запусками Actions: `actions/cache` по `manifest.json` + ISO (см. `recomp.yml`).

## Локальный запуск
```bash
pip install megapy  # опционально; без него работает прямой API
python3 tools/mega_download.py --url "https://mega.nz/file/KgoUlabS#8_9KrxsvvZeORpbwDf0bAywd-I0RHBEMIek6w1ODh5c" --out game/
python3 tools/iso_analyzer.py game/*.iso --out docs/ISO_ANALYSIS.md --json-out iso-report.json
```

## GitHub Actions
Workflow **Recompilation (PPU/SPU)** (`recomp.yml`): checkout → Python → кэш → скачивание →
анализ ISO → лифтинг `ps3recomp` → статистика → артефакты (`iso-report`, `recomp-stats`,
`recompiled-code`). Игровые файлы в Releases не публикуются.

## Ограничения и ошибки
- Обычная ссылка MEGA — не прямая HTTP-ссылка: нужен API/MEGAcmd (это и делает загрузчик).
- Если ссылка недоступна/приватна: загрузчик печатает конкретную причину
  (HTTP-статус, quota, «file not found») и предлагает авторизованный доступ
  (MEGA email/password через GitHub Secrets `MEGA_EMAIL`/`MEGA_PASSWORD` — не в Git).
- Большие ISO (≥7 GB): 64-битные смещения, стриминг в файл, без загрузки в RAM.
