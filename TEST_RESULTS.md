# TEST_RESULTS.md — результаты проверок

## 2026-12-09 — локальные проверки и GitHub Actions

| Проверка | Результат |
|---|---|
| `python3 -m pytest tools/test_tools.py -v` | ✅ 36/36 PASS; только синтетические данные/mock, без ISO игры и сети |
| `python3 -m py_compile tools/*.py` | ✅ PASS |
| Публичные config/compat/workflow/test-файлы | ✅ исходный MEGA link/key удалён; config JSON валиден, workflow ждёт Secret `MEGA_LINK` |
| Dependency inventory на синтетических PPU imports/EBOOT/PRX exports | ✅ проверяет table ranges, NID/library links, EBOOT zero-count imports; cross-module links без статической линковки блокируют gate |
| Upstream `elf_parser.py` integration на синтетических EBOOT/PRX ELF | ✅ прямой запуск pinned parser, EBOOT OPD mapping и PRX import/export cross-check |
| `--help` для `mega_download.py`, `iso_analyzer.py`, `recompile_game.py`, `recomp_stats.py` | ✅ PASS |
| MEGA `--dry-run` | ✅ ссылка распознана; сетевой запрос не выполнялся |
| ISO CLI на синтетическом ISO с корректными PARAM.SFO/EBOOT | ✅ exit 0; отчёт Stage 1 полный |
| ISO CLI на синтетическом ISO с неизвестным регионом | ✅ exit 1; Markdown/JSON сохранены с blocker |
| YAML-разбор всех workflow (`yaml` 2.8.1) | ✅ PASS |
| Проверка схемы GitHub Actions (`action-validator` 0.6.0) | ✅ PASS; glob-проверка путей не поддерживается этим валидатором |
| `bash -n` для 19 встроенных shell-шагов всех workflow | ✅ PASS |
| CI trigger/schema validator coverage | ✅ path filter covers all `.github/workflows/**`; local action-validator + YAML and shell checks pass |
| Android build/QA scaffolds | ✅ статически проверены; Build требует успешный Stage 2 run/artifact и повторный gate, затем явно FAIL до реализации Runtime/APK; QA явно FAIL без harness |
| GitHub CI run `48262383549` на commit `3de3e83` | ✅ success: unit-тесты, schema/YAML и shell validation всех workflow, CLI; Node 20 deprecation warning для checkout@v4/setup-python@v5 |
| GitHub Actions CI run `48253083466` на commit `8c3de71` | ✅ success, unit tests и CLI прошли; Node 20 deprecation warning для checkout@v4/setup-python@v5 |
| GitHub Actions Recomp run `48253083315` | ⚠️ preflight получил пустой `MEGA_LINK`; остальные игровые шаги пропущены |
| Artifact run `48253083315` | ✅ 1.8 KB metadata-only; ISO/SELF/PRX/code не скачивались и не загружались |
| MEGA API на настоящем ISO | ⏳ не запускался; ранее sandbox-проба API завершилась TLS EOF |
| ISO Ice Age 3 / Title ID / регион / версия | ⏳ не подтверждены |
| SELF decrypt / PPU+SPU lift на бинарниках игры | ⏳ не запускались |
| Сборка Runtime/APK/эмулятор/TECNO Spark Go 1 | ⏳ не выполнялись; за гейтом Stage 2 |

**Ограничение:** положительный fixture статистического гейта — искусственный JSON для
проверки логики. Он не является данными/результатом Ice Age 3 и не закрывает Stage 1/2.
Полный `actionlint` локально не запускался; `action-validator` не проверяет glob-пути.
GitHub CI выполнил тесты на runner; Recomp workflow проверен только до preflight Secret —
загрузки/анализа ISO и лифтинга игры не было.

## 2026-12-09 — исходный CI до усиления

GitHub Actions run `48238380060`, workflow `CI (инструменты)` — success, 13s, commit
`aca4b4e`; это исторический прогон предыдущей версии инструментов.

## Шаблон будущих игровых тестов

| Дата | Этап | Что проверялось | Результат | FPS / Frame Time / CPU / RAM | Ссылка на лог/артефакт |
|---|---|---|---|---|---|
| | | | | | |

> Не объявлять этап/функцию пройденными без фактического лога/артефакта и фиксировать
> ограничения отдельно в `BUGS.md`.
