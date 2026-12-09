# TEST_RESULTS.md — результаты проверок

## 2026-12-09 — актуальный реальный Stage 1/2 run и opcode diagnostics

| Проверка | Результат |
|---|---|
| GitHub CI run `48298065856` на commit `ceefced` | ✅ success; тесты, workflow schema/shell validation и CLI jobs прошли |
| Реальный Recomp run `48298065667` на `ceefced` | ⚠️ Secret preflight, ISO download, Stage 1 и SELF setup прошли; строгий Stage 2 FAIL: EBOOT 15 556 TODO, lost continuation `0x0067C348`, 42 unresolved HLE/dependency records |
| PPU/SPU evidence `48298065667` | ⚠️ `functions=34537/26860`, `missing=0`, `failed_modules=1`, `TODO=15556`; SPU `candidates=2`, `registered=2`, `unsupported=0`, `complete=True` |
| Opcode-family annotations | ⚠️ `encoded=15556/15556`; группы перечислены в `BUGS.md`. Сопоставлены с закреплённым upstream decoder, но без слов/контекста реальной игры не подтверждена ни одна ISA-семантика |
| Metadata artifact `ice-age3-analysis-48298065667` | ⚠️ 16,604 bytes создан; `gh run download` и logs endpoint вернули `EOF` на signed artifact-storage host. GitHub API annotations доступны, полный JSON/Markdown локально не изучен |
| Capstone/address-enhanced diagnostics | ⏳ Изменения в рабочей копии; следующий Recomp run ещё не запускался |
| `pytest tools/test_tools.py -q` (без/с Capstone) | ✅ 48/48 + 48/48 PASS; только synthetic fixtures, без ISO/игровых данных |
| Реальная полнота/играбельность Ice Age 3 | ❌ не подтверждена; Stage 2 gate остаётся FAIL |

В report/annotation никогда не записываются сырые PPU instruction words или generated C/C++.
Новые временные markers добавляют адрес к TODO только на runner; report содержит только
Capstone mnemonic/opcode-family и distinct/zero/max-repeat aggregates. Классификация Capstone —
подсказка, не семантическое доказательство. Строгие gate conditions не меняются.

## 2026-12-09 — предыдущий реальный Stage 1/2 run

| Проверка | Результат |
|---|---|
| GitHub CI run `48286866024` на commit `d84bceb` | ✅ success; предшествовал первым real diagnostics |
| Реальный Recomp run `48286866030` | ⚠️ Stage 1/SELF setup прошли; строгий Stage 2 завершился FAIL на PPU TODO/continuation и 42 unresolved HLE/dependency records |
| SPU inventory run `48286866030` | ✅ candidates=2, registered=2, unsupported=0, `complete=True` |
| Metadata-only artifact `48286866030` | ⚠️ 16 KB создан; скачивание в sandbox завершилось `EOF`; игровых файлов не запрашивалось |
| `python -m pytest tools/test_tools.py -q` | ✅ 46/46 PASS, только synthetic fixtures |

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
