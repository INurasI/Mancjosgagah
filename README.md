# Ice Age 3 (PS3) → нативный Android ARM64

Полноценный нативный порт **Ice Age 3: Dawn of the Dinosaurs (PS3)** на Android
через статическую рекомпиляцию PPU/SPU в C/C++ и собственный Runtime с Vulkan.
Это **не** эмулятор PS3, не Winlator/Wine и не запуск оригинального ELF в эмуляторе.

> Статус: **Этап 0 выполнен; Stage 1 прошёл в последнем real Actions run
> `48338786385` (commit `795a5d0`); строгий Stage 2 завершился FAIL**. EBOOT: 15 556 PPU
> TODO, один failed PPU-модуль, 36 unresolved dependencies и 36 unresolved HLE handlers.
> SPU inventory: 2/2 registered, `complete=True`. Инструментальный CI run `48338786136` успешен.
>
> Новый run подтверждает, что source-audited runtime inventory учёл шесть уже wired
> context-aware HLE handlers: прежние 42 unresolved сократились до 36. Локальный pinned
> source audit подтвердил 45 direct registration calls, шесть разрешённых реализаций,
> 1 244 generated NIDs и объединённые 1 250 unique handlers. Strict gate не менялся;
> remaining 36 и PPU TODO всё ещё блокируют Stage 2. Check-run `148427113473` вновь
> подтвердил полные 584/584 opcode-family buckets и `15556/15556` TODO. Raw instruction
> words и адреса в диагностике не публикуются. PPU semantics, игровой PASS, Android APK,
> 60 FPS и полная совместимость не заявляются.
>
> Metadata-only artifact `ice-age3-analysis-48338786385` создан (26 120 bytes, ID
> `16303451322`); скачать ZIP не удалось (`EOF` на signed storage host), поэтому manifest
> source counters непосредственно из него не прочитаны. ISO, SELF, PRX и generated C/C++
> не хранятся в Git. MEGA link/key остаются только в GitHub Secret `MEGA_LINK`.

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
| `docs/ISO_ANALYSIS.md` | Шаблон; фактические metadata доступны только в Actions artifact |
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
