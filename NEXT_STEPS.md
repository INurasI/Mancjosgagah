# NEXT_STEPS.md — ближайшие задачи

## Задача 1. Зафиксировать реальные metadata ISO (Этап 1)
- **Статус:** реальный Recomp run `48303427064` прошёл загрузку ISO и `Анализ ISO (Этап 1)`, затем SELF setup и Stage 2.
- **Ограничение:** metadata-only artifact `ice-age3-analysis-48303427064` (18 793 bytes, ID `16284873696`) создан, но `gh run download` завершился `EOF` на signed artifact-storage host. Title ID, регион, версия и SHA-256 из полного `iso-report.json` не перенесены в `compat/`/репозиторий.
- **Raw words:** manifest намеренно сохраняет только агрегаты; raw PPU words в report не сериализуются. Artifact download не сможет дать instruction words, даже если станет доступен.
- **Действие:** при восстановлении artifact storage прочитать только JSON/Markdown metadata. Не скачивать/публиковать ISO, SELF, PRX или generated C/C++ игры.

## Задача 2. Закрыть реальные Stage 2 PPU/HLE блокеры
- **Статус:** run `48303427064` завершился FAIL: EBOOT `TODO=15556`, потерянное продолжение `0x0067C348`, один failed PPU module и 42 unresolved HLE/dependency records. Сводка: `functions=34537/26860`, `missing=0`; SPU inventory `2/2 registered`, `unsupported=0`, `complete=True`.
- **Подтверждённая диагностика:** Capstone 5.0.7 распознал `108/15556`, не распознал `15448`; global shape `distinct=4018`, `zero=2665`, `max-repeat=2665`. Per-family annotations доступны только для первых шести top groups: `op00` имеет `23 recognized/10508 unrecognized`, mnemonic `attn:23`; `op11`, `op09`, `op01`, `op16`, `op05` распознали 0. Остальные 85 recognized не удалось распределить по семействам из опубликованных annotations.
- **Annotation limitation:** workflow просил 12 family details, но check-run API показал 10 notices всего: 4 общих сводки плюс первые 6 family details; поздние reference/HLE/dependency notices также отсутствовали. Локально изменён workflow: top-12 details теперь собираются одной annotation; реальное подтверждение ждёт push/run.
- **Только подтверждённый случай `attn`:** generic QEMU имеет exact decode pattern для `0x00000200`, но Capstone smoke-test также пометил `0x00000201` как `attn`; actual game words недоступны и в report не сохраняются. В `scan_lift_output()` добавлен только агрегированный счётчик точных совпадений с generic QEMU pattern, выводимый в семейной сводке. QEMU system-mode behavior не подтверждает PS3 PPU semantics; PPU behavior и gate не менялись.
- **Действие по HLE:** сопоставить все 42 подтверждённых NID/library pairs с authoritative symbol/behavior sources и реализовать только проверенные обработчики. Пустые заглушки и фиктивный `CELL_OK` запрещены.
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
