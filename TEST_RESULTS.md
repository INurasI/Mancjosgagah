# TEST_RESULTS.md — результаты проверок

## 2026-12-09 — последний реальный Stage 1/2 run и opcode diagnostics (`48303427064`)

| Проверка | Результат |
|---|---|
| GitHub CI run `48303427104` на commit `995f06d` | ✅ success; CI unit tests, workflow validation и CLI jobs прошли |
| Реальный Recomp run `48303427064` на commit `995f06d` | ⚠️ ISO download, Stage 1 и SELF setup прошли; strict Stage 2 FAIL: EBOOT 15 556 TODO, lost continuation `0x0067C348`, 42 unresolved HLE/dependency records |
| PPU/SPU evidence | ⚠️ `functions=34537/26860`, `missing=0`, `failed_modules=1`, `TODO=15556`; SPU `candidates=2`, `registered=2`, `unsupported=0`, `complete=True` |
| PPU TODO aggregate / Capstone 5.0.7 | ⚠️ `encoded=15556/15556`, `distinct=4018`, `zero=2665`, `max-repeat=2665`; recognized 108, unrecognized 15 448. Unrecognized не доказывает reserved/invalid |
| Доступные per-family annotations | ⚠️ API check-run `148301461646` показывает первые шесть деталей: `op00` recognized 23 / unrecognized 10 508 (`attn:23`), `op11/op09/op01/op16/op05` — по 0 recognized. Подробная таблица в `BUGS.md`; остальные 85 recognized не распределены доступными annotations |
| Annotation publication | ⚠️ Видно ровно 10 notices: четыре сводки + шесть family details; workflow просил до 12. Поздние reference/HLE/dependency notices также не видны; вероятно, достигнут лимит notices одного шага |
| Artifact `ice-age3-analysis-48303427064` | ⚠️ 18 793 bytes, ID `16284873696`; `gh run download` завершился `EOF`. Полный JSON/Markdown локально не прочитан |
| Capstone `attn` / QEMU research | ⚠️ Подтверждено только aggregate `attn:23` в `op00`. QEMU pattern кодирует `0x00000200`; Capstone smoke-test пометил и `0x00000201` как `attn`. Сырые слова игры не доступны и не сохраняются в report; PS3 PPU semantics не подтверждена |
| `pytest tools/test_tools.py -q` (без/с Capstone) | ✅ 48/48 + 48/48 PASS на synthetic fixtures, без ISO/игровых данных |
| Реальный PPU/SPU Stage 2 / Android / игровой запуск | ❌ Stage 2 FAIL; Runtime/APK и игровой PASS не подтверждены |

`scan_lift_output()` сериализует агрегаты family/mnemonic/shape, а не raw instruction words;
workflow artifact allow-list не содержит generated C/C++. Поэтому точные слова из этого artifact
невозможно извлечь даже после скачивания ZIP. Capstone — reference decoder, не семантическое
доказательство; строгий gate не менялся.

## 2026-12-09 — локальная проверка diagnostic refinement (без real ISO)

| Проверка | Результат |
|---|---|
| `pytest tools/test_tools.py -q` без/с Capstone | ✅ 50/50 + 50/50 PASS; synthetic fixtures только |
| Exact generic-QEMU ATTN pattern counter | ✅ synthetic `0x00000200` counted; `0x00000201` excluded; raw word not returned in metrics |
| Inline workflow annotation | ✅ synthetic manifest: одна family-detail annotation содержит все 12 групп; synthetic gate по-прежнему завершает шаг ошибкой |
| `py_compile`, `git diff --check`, YAML, embedded shell/Python, action-validator | ✅ PASS; action-validator повторил предупреждение о неподдерживаемой glob validation |
| Новый real ISO run с изменённой диагностикой | ⏳ ещё не выполнялся |

Эти unit/inline-workflow результаты синтетические и не подтверждают encoding distribution в игре.
Диагностический счётчик и формат annotation не меняют строгий Stage 2 gate.

## 2026-12-09 — предыдущий реальный run (`48301655900`)

- Stage 1 и SELF setup прошли; strict Stage 2 завершился FAIL с теми же ключевыми blockers.
- Capstone 5.0.7 распознал 108/15 556, включая 23 words в `op00` (mnemonic по family тогда ещё не был доступен); остальные 15 448 не распознаны.
- Artifact `ice-age3-analysis-48301655900` (17 668 bytes) был создан, но скачивание завершилось `EOF`; per-family refinement был добавлен после этого прогона.

В report/annotation raw PPU instruction words, addresses и generated C/C++ не публикуются. Временные
markers с address/raw существуют только на runner; artifact содержит только aggregate counts. Не
трактовать synthetic tests как подтверждение для игры.

## 2026-12-09 — предыдущий реальный Stage 1/2 run

| Проверка | Результат |
|---|---|
| GitHub CI run `48286866024` на commit `d84bceb` | ✅ success; предшествовал первым real diagnostics |
| Реальный Recomp run `48286866030` | ⚠️ Stage 1/SELF setup прошли; строгий Stage 2 завершился FAIL на PPU TODO/continuation и 42 unresolved HLE/dependency records |
| SPU inventory run `48286866030` | ✅ candidates=2, registered=2, unsupported=0, `complete=True` |
| Metadata-only artifact `48286866030` | ⚠️ 16 KB создан; скачивание в sandbox завершилось `EOF`; игровых файлов не запрашивалось |
| `python -m pytest tools/test_tools.py -q` | ✅ 46/46 PASS, только synthetic fixtures |

## 2026-12-09 — исторические локальные проверки и GitHub Actions (до real ISO runs)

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
Строка про `48253083315` ниже — исторический preflight-only run; поздний реальный run
`48303427064` действительно загрузил/проанализировал ISO и выполнил Stage 2, который
завершился FAIL. Не подменять результаты synthetic tests этим реальным прогоном или наоборот.

## 2026-12-09 — исходный CI до усиления

GitHub Actions run `48238380060`, workflow `CI (инструменты)` — success, 13s, commit
`aca4b4e`; это исторический прогон предыдущей версии инструментов.

## Шаблон будущих игровых тестов

| Дата | Этап | Что проверялось | Результат | FPS / Frame Time / CPU / RAM | Ссылка на лог/артефакт |
|---|---|---|---|---|---|
| | | | | | |

> Не объявлять этап/функцию пройденными без фактического лога/артефакта и фиксировать
> ограничения отдельно в `BUGS.md`.
