# Ice Age 3 (PS3) → нативный Android ARM64

Полноценный нативный порт **Ice Age 3: Dawn of the Dinosaurs (PS3)** на Android
через статическую рекомпиляцию PPU/SPU в C/C++ и собственный Runtime с Vulkan.
Это **не** эмулятор PS3, не Winlator/Wine и не запуск оригинального ELF в эмуляторе.

> Статус: **Этап 0 выполнен; Этапы 1–2 ещё не подтверждены**. Инструменты и workflow
> подготовлены, но ISO не скачан и рекомпиляция на игровых файлах не запускалась.
> Тестовый прогон после изменений не заменяет фактический результат GitHub Actions.
> Не обещаем 60 FPS и полную совместимость до реальных тестов.

## Быстрый старт (для будущих AI-агентов и разработчиков)

1. Прочитайте `AGENTS.md`, затем `mid.md`, `PROGRESS.md`, `NEXT_STEPS.md`.
2. Workflow **Recompilation (PPU/SPU)** запускается при изменениях инструментов в
   рабочей ветке; после появления workflow в `main` его можно запускать вручную.
   Для запуска требуется GitHub Actions secret `MEGA_LINK`; ссылка и ключ не хранятся
   в публичном репозитории или в открытых workflow inputs.
3. В Actions публикуются только отчёты и статистика. ISO, SELF, PRX и сгенерированный
   игровой C/C++ не сохраняются как артефакты и удаляются с runner.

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
| `tools/mega_download.py` | MEGAcmd/`mega.py`: декодирование MEGA, MAC + SHA-256 |
| `tools/iso_analyzer.py` | Потоковый ISO-анализ: PARAM.SFO, модули, хеши, выборочное извлечение |
| `tools/recompile_game.py` | PPU/SPU-лифтинг, SELF/PRX, журнал проверок (Этап 2) |
| `tools/recomp_stats.py` | Строгий гейт: PPU/SPU, PRX dependencies, ноль TODO/unlinked imports/неизвестных HLE NID |
| `config/game.json` | Метаданные игры; MEGA link/key задаётся только через GitHub Secret |
| `compat/` | Профили совместимости по версиям диска |
| `android/` | Android-часть (открывается после гейта рекомпиляции) |
| `.github/workflows/` | Unit-тесты инструментов и workflow анализа/лифтинга |

## Целевое устройство

TECNO Spark Go 1: ARM64, Android 14 Go Edition, 3 GB RAM, 64 GB storage.
Оптимизация под слабые устройства — приоритет, а не «мощные флагманы».

## Лицензии

- `ps3recomp` — MIT (Ned Heller / sp00nznet).
- `demons-souls-recomp` — MIT (см. его LICENSE).
- `Resistance2Port` — MIT для собственного кода; RPCS3-патч внутри — GPL-2.0.
- Игровые файлы Ice Age 3 **не** входят в репозиторий и не публикуются в Releases.
