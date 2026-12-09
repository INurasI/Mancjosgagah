# NEXT_STEPS.md — ближайшие задачи

## Задача 1. Зафиксировать реальные metadata ISO (Этап 1)
- **Статус:** Recomp run `48286866030` прошёл загрузку ISO и шаг `Анализ ISO (Этап 1)`, затем продолжил к SELF и Stage 2.
- **Ограничение:** metadata-only artifact есть (16 KB), но его скачивание из sandbox завершилось `EOF`; Title ID, регион, версия и SHA-256 пока не перенесены в `compat/`/репозиторий.
- **Действие:** при доступе к artifact прочитать только JSON/Markdown metadata. Не скачивать/публиковать ISO, SELF, PRX или C/C++ игры.

## Задача 2. Закрыть реальные Stage 2 PPU/HLE блокеры
- **Статус:** run `48286866030` завершился FAIL; фактические причины и NID list сохранены в `BUGS.md`. SPU inventory прошёл: 2/2 registered, `complete=True`.
- **Текущая диагностика:** изменения в `tools/recompile_game.py` добавляют raw encoding только к TODO-комментариям во временном generated C/C++ и публикуют в manifest/annotation агрегированные opcode-family counts, не сами words.
- **Действие:** после push этих изменений выполнить новый полный Recomp run; по grouped opcode counts определить недостающий decode/lift или reserved instruction behavior; затем разбирать все 42 HLE NID/library pairs и реализовывать подтверждённую семантику обработчиков.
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
