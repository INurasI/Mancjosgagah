# Ice Age 3 (PS3) → нативный Android ARM64

Полноценный нативный порт **Ice Age 3: Dawn of the Dinosaurs (PS3)** на Android
через статическую рекомпиляцию PPU/SPU в C/C++ и собственный Runtime с Vulkan.
Это **не** эмулятор PS3, не Winlator/Wine и не запуск оригинального ELF в эмуляторе.

> Статус: **Этап 0–1 (аудит + фундамент)**. Полная рекомпиляция ещё не выполнена —
> она требует скачивания ISO с MEGA в GitHub Actions (см. `docs/MEGA_DOWNLOAD.md`).
> Не обещаем 60 FPS и полную совместимость до реальных тестов.

## Быстрый старт (для будущих AI-агентов и разработчиков)

1. Прочитайте `AGENTS.md`, затем `mid.md`, `PROGRESS.md`, `NEXT_STEPS.md`.
2. Запустите рекомпиляцию: GitHub → Actions → **Recompilation (PPU/SPU)** → Run workflow.
   Ссылка MEGA по умолчанию берётся из `config/game.json` (можно переопределить input'ом).
3. Результаты: артефакты `iso-report`, `recomp-stats`, `recompiled-code` + файлы памяти.

## Структура

| Путь | Назначение |
|---|---|
| `AGENTS.md` | Постоянные инструкции для AI-агентов |
| `mid.md` | Подробная техническая память |
| `PROGRESS.md` / `NEXT_STEPS.md` / `DECISIONS.md` | История, задачи, решения |
| `BUGS.md` / `TEST_RESULTS.md` / `BUILD_HISTORY.md` | Баги, тесты, сборки |
| `docs/AUDIT.md` | Аудит ps3recomp / Demon's Souls Recomp / Resistance 2 Port |
| `docs/TECH_PLAN.md` | Технический план по этапам 1–8 |
| `docs/ISO_ANALYSIS.md` | Отчёт по ISO (заполняется после скачивания) |
| `docs/MEGA_DOWNLOAD.md` | Как работает загрузчик MEGA |
| `tools/mega_download.py` | Загрузчик MEGA (MEGAcmd → megapy → прямой API) |
| `tools/iso_analyzer.py` | Анализ ISO: PARAM.SFO, EBOOT, PRX, SPU, хеши |
| `tools/recomp_stats.py` | Статистика полноты PPU/SPU-рекомпиляции |
| `config/game.json` | Конфигурация игры и ссылка MEGA |
| `compat/` | Профили совместимости по версиям диска |
| `android/` | Android-часть (открывается после гейта рекомпиляции) |
| `.github/workflows/` | CI, рекомпиляция, сборка APK, QA |

## Целевое устройство

TECNO Spark Go 1: ARM64, Android 14 Go Edition, 3 GB RAM, 64 GB storage.
Оптимизация под слабые устройства — приоритет, а не «мощные флагманы».

## Лицензии

- `ps3recomp` — MIT (Ned Heller / sp00nznet).
- `demons-souls-recomp` — MIT (см. его LICENSE).
- `Resistance2Port` — MIT для собственного кода; RPCS3-патч внутри — GPL-2.0.
- Игровые файлы Ice Age 3 **не** входят в репозиторий и не публикуются в Releases.
