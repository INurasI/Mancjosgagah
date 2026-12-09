# PROGRESS.md — история прогресса

## 2026-12-09 — Этап 0: аудит и фундамент

- Изучен публичный репозиторий; на старте был только `README.md`.
- Выполнен аудит `ps3recomp` (MIT), `demons-souls-recomp` (MIT) и `Resistance2Port`
  (с отдельным учётом GPL-2.0 RPCS3-патча). Подробности — `docs/AUDIT.md`.
- Проверена публичная страница MEGA: `Lednikovyj period 3 - E'ra dinozavrov (Russia).iso`,
  заявленный размер 4.11 GB. Это не подтверждает структуру ISO, Title ID или регион.
- Базовый фундамент отправлен в GitHub коммитом `aca4b4e` на
  `arena/4393ab81-mancjosgagah`.
- Ни ISO, ни рекомпиляция, ни Android/APK не были выполнены.

## 2026-12-09 — исправление и усиление конвейера

- MEGA-загрузчик использует MEGAcmd/`mega.py==1.0.8`, требует HTTPS file-link,
  проверяет встроенный MEGA MAC и SHA-256; настоящий сетевой download не тестировался.
  MEGA URL/key удалён из публичного config/test/workflow; recomp workflow требует GitHub Secret
  `MEGA_LINK` и проверяет его наличие до checkout крупных зависимостей.
  Исправлены повреждённый manifest и уборка временной загрузки через `TMPDIR`.
- ISO-анализатор разбирает стандартные PSF entries, работает потоково, считает SHA-256,
  извлекает только нужные модули во временный каталог и блокирует Stage 1 при неполных
  метаданных, неизвестном регионе, нестандартных основных путях или multi-extent модулях.
- Добавлен `tools/recompile_game.py`: SELF/fSELF, PPU EBOOT, PRX-релокации, SPU discovery,
  HLE NID inventory и dependency graph по библиотеке/NID. EBOOT exports независимо разбираются
  через закреплённый `elf_parser.py`; PRX imports/exports сверяются с ELF-таблицами. Любые
  неполные/неоднозначные/unlinked dependencies и data imports/exports блокируют PASS.
- `tools/recomp_stats.py` проверяет найденные PPU-функции, TODO/unsupported, внешние цели,
  dependency inventory, релокации, HLE imports, полный SPU inventory и ошибки pipeline.
  Отсутствие SPU-кандидатов само по себе PASS не даёт.
- Workflow закрепляет `ps3recomp` commit `e85647a...` и MIT SELF-tools commit `50e2e9a...`;
  ISO/SELF/PRX/C/C++ остаются во временном runner-каталоге. Artifact path больше не зависит
  от env, записанной через `$GITHUB_ENV`; перед upload staging допускает только JSON manifest.
  В job добавлен безусловный финальный отказ при непройденном гейте, `continue-on-error`
  на шаге лифтинга/статистики удалён.
- Проверки локально: **36/36 unit-тестов**, `py_compile`, CLI, синтетические ISO/dependency cases,
  YAML/schema validation и `bash -n` всех 18 shell-шагов прошли.
- Push commit `8c3de71`: CI tools прошёл (Actions run `48253083466`). Recomp workflow
  (`48253083315`) завершился на preflight: переменная `MEGA_LINK` в job оказалась пустой;
  ISO download, Stage 1 и лифтинг не запускались. Только отчётный artifact (1.8 KB), без игровых файлов.
- Этапы 1/2 остаются незавершёнными; перед повторным запуском владелец должен настроить
  Actions Secret `MEGA_LINK`.

## 2026-12-09 — дополнительные fail-closed workflow-гейты

- CI теперь запускается при изменении любого workflow; добавлены action schema validation,
  YAML parsing и `bash -n` для всех встроенных shell-шагов.
- Android build workflow принимает только успешный Recomp run того же репозитория,
  ветки и commit, скачивает только report artifact и повторно проверяет manifest через
  `recomp_stats.py`. Пока Runtime/Gradle/APK нет, job явно завершается ошибкой; сборка
  не изображается успешной.
- QA workflow больше не запускает пустой Android emulator job и не выдаёт ложный PASS;
  он явно сообщает, что APK и тестовые сценарии ещё не реализованы.
- Локальная проверка: 36/36 unit-тестов, `py_compile`, CLI, action-validator и YAML/shell
  validation всех 4 workflow (19 `run`-шагов) прошли. GitHub CI run `48262383549` на commit
  `3de3e83` — success (тесты, workflow validation, CLI). Реальных игровых данных нет.

## Этапы 1–8

1. Исследование ISO — pending.
2. Полная PPU/SPU-рекомпиляция — pending; совместимость/полнота неизвестны.
3. Android ARM64 Runtime — не начат (гейт Stage 2).
4. RSX → Vulkan — не начат.
5. Аудио — не начато.
6. Сенсорное управление — не начато.
7. Сохранения — не начаты.
8. Launcher/APK/QA — не начаты.
