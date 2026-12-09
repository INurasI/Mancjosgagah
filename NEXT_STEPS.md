# NEXT_STEPS.md — ближайшие задачи

## Задача 1. Зафиксировать реальные metadata ISO (Этап 1)
- **Статус:** Recomp run `48298065667` прошёл загрузку ISO и шаг `Анализ ISO (Этап 1)`, затем продолжил к SELF и Stage 2.
- **Ограничение:** metadata-only artifact (16,604 bytes) создан, но `gh run download` завершился `EOF` на signed artifact-storage host; Title ID, регион, версия и SHA-256 пока не перенесены в `compat/`/репозиторий. Check-run annotations доступны.
- **Действие:** при разрешённом доступе к artifact прочитать только JSON/Markdown metadata. Не скачивать/публиковать ISO, SELF, PRX или C/C++ игры.

## Задача 2. Закрыть реальные Stage 2 PPU/HLE блокеры
- **Статус:** run `48298065667` завершился FAIL: EBOOT 15 556 TODO и потерянное продолжение `0x0067C348`, 42 unresolved HLE/dependency edges. SPU inventory прошёл: 2/2 registered, `complete=True`.
- **Текущая диагностика:** annotations показали крупнейшие families `op00:10531`, `op11:634`, `op09:444`, `op01:401`, `op16:351`, `op05:349`, `op3F_xo3AC:311`, `op06:278`, `op3F_xo3C0:226`, `op3F_xo3C8:122`, `op3F_xo2CA:75`, `op3F_xo3A6:69`. С pinned disassembler сопоставлены пути `.word`/generic VMX fallback, но без сырых слов нельзя объявить эти кодировки валидными или зарезервированными. TODO mnemonic counters старого прогона теряли `?` у `rld??`, `ld?`, `std?`.
- **Действие:** обновлённая instrumentation для следующего полного run пишет address/raw только во временные TODO-комментарии и сохраняет в report только агрегаты Capstone-reference mnemonic по opcode family плюс counts `distinct/zero/max-repeat` без слов. Capstone — подсказка, не семантическое доказательство; строгий gate не зависит от reference decode. По результату подтверждать valid instructions и менять decoder/lifter только с адресным/контекстным разбором и синтетическим тестом; отдельно разбирать все 42 HLE NID/library pairs.
- **Критерии:** строгий gate остаётся без изменений: 100% найденных PPU-функций, ноль TODO/unsupported SPR/потерянных continuations/external targets, полный EBOOT/PRX export/import inventory, полный library/NID dependency graph без неизвестных/неоднозначных/unlinked imports, подтверждённые релокации и полный SPU inventory. Если SPU-кода нет, автоматический PASS запрещён без отдельного подтверждения.
- **При FAIL:** сохранить причины/metadata и обновить `BUGS.md`; не подменять семантику заглушками и не ослаблять gate.
- **Ограничение:** статический кодогенератор не доказывает запуск или проходимость игры.

## Задача 3. Android ARM64 Runtime (Этап 3) — только после подтверждённого Stage 2
Build workflow принимает ID успешного Recomp run с тем же commit и повторно проверяет
manifest строгим гейтом; после этой проверки он пока намеренно FAIL, потому что Runtime,
Gradle-проект и APK ещё не реализованы. QA workflow также не является тестом до появления
APK и реального harness. Не считать статическую проверку Stage 2 играбельностью.

Далее: NDK/arm64-v8a, память, PPU/SPU Runtime, syscalls/HLE, файловая система, таймеры,
аудио, ввод. Реальная сборка `libmain.so` и тестирование на Android.

## Задача 4. RSX → Vulkan (Этап 4)
Команды/состояния, текстуры, шейдеры и кэш; фиксировать корректность изображения и
известные ограничения, не считать компиляцию шейдера доказательством рендера игры.

## Задача 5. Аудио, управление, сохранения, Launcher (Этапы 5–8)
Только рабочие настройки и реальные интеграции. SAF/Direct ISO Access, persistent URI,
64-bit offsets, поддержка ISO ≥7 GB; ISO не копируется в APK.

## Задача 6. QA и замеры
Actions CI/эмулятор + реальное TECNO Spark Go 1: logcat, FPS, Frame Time, CPU/RAM,
скриншоты/логи. APK build или эмулятор не заменяет проверку на целевом устройстве.

## Сохранять память
После каждого фактического этапа обновить `PROGRESS.md`, `TEST_RESULTS.md`, `BUGS.md`,
`BUILD_HISTORY.md` и при необходимости `compat/`; затем commit + push только в текущую ветку.
