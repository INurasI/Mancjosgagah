# TEST_RESULTS.md — результаты проверок

## 2026-12-09 — инструменты и workflow (локально)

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
| YAML-разбор обоих workflow (`yaml` 2.8.1) | ✅ PASS |
| Проверка схемы GitHub Actions (`action-validator` 0.6.0) | ✅ PASS; glob-проверка путей не поддерживается этим валидатором |
| `bash -n` для встроенных shell-шагов `recomp.yml` | ✅ PASS |
| MEGA API на настоящем ISO | ⏳ не запускался; ранее sandbox-проба API завершилась TLS EOF |
| Workflow `Recompilation (PPU/SPU)` в GitHub Actions | ⏳ не запускался; проверена только локальная схема/синтаксис |
| ISO Ice Age 3 / Title ID / регион / версия | ⏳ не подтверждены |
| SELF decrypt / PPU+SPU lift на бинарниках игры | ⏳ не запускались |
| Сборка Runtime/APK/эмулятор/TECNO Spark Go 1 | ⏳ не выполнялись; за гейтом Stage 2 |

**Ограничение:** положительный fixture статистического гейта — искусственный JSON для
проверки логики. Он не является данными/результатом Ice Age 3 и не закрывает Stage 1/2.
Полный `actionlint` локально не запускался; валидированы YAML-схема и синтаксис shell,
но не фактическое исполнение workflow на GitHub-hosted runner.

## 2026-12-09 — исходный CI до исправлений

GitHub Actions run `48238380060`, workflow `CI (инструменты)` — success, 13s, commit
`aca4b4e`. Этот прогон относился к предыдущей версии инструментов и не подтверждает
текущие изменения. Новый CI ожидает push.

## Шаблон будущих игровых тестов

| Дата | Этап | Что проверялось | Результат | FPS / Frame Time / CPU / RAM | Ссылка на лог/артефакт |
|---|---|---|---|---|---|
| | | | | | |

> Не объявлять этап/функцию пройденными без фактического лога/артефакта и фиксировать
> ограничения отдельно в `BUGS.md`.
