# NEXT_STEPS.md — ближайшие задачи

## Задача 1. Зафиксировать реальные metadata ISO (Этап 1)
- **Статус:** Recomp run `48301655900` прошёл загрузку ISO и шаг `Анализ ISO (Этап 1)`, затем продолжил к SELF и Stage 2.
- **Ограничение:** metadata-only artifact `ice-age3-analysis-48301655900` (17,668 bytes) создан, но `gh run download` завершился `EOF` на signed artifact-storage host; Title ID, регион, версия и SHA-256 пока не перенесены в `compat/`/репозиторий. Check-run annotations доступны.
- **Действие:** при доступе к artifact прочитать только JSON/Markdown metadata. Не скачивать/публиковать ISO, SELF, PRX или C/C++ игры.

## Задача 2. Закрыть реальные Stage 2 PPU/HLE блокеры
- **Статус:** run `48301655900` завершился FAIL: EBOOT 15 556 TODO и потерянное продолжение `0x0067C348`, 42 unresolved HLE/dependency edges. SPU inventory прошёл: 2/2 registered, `complete=True`.
- **Текущая диагностика:** Capstone 5.0.7 распознал лишь 108/15 556 TODO; 15 448 остались unrecognized. Из 10 531 `op00`-групповых TODO 10 508 не распознаны, 23 распознаны. В общей статистике 2 665 TODO-слов нулевые; unique=4 018, max-repeat=2 665. Это не доказывает invalid/reserved для нераспознанных слов; artifact JSON недоступен, чтобы разложить 108 recognized по mnemonic/family.
- **Действие:** обновлённая instrumentation в текущей рабочей копии добавляет per-family aggregate: Capstone recognized/unrecognized, top mnemonics и counts distinct/zero/max-repeat. Сырые words/addresses/C/C++ не публикуются. Прогнать Recomp ещё раз после push, посмотреть annotations; до этого не менять PPU semantics. Затем разбирать все 42 HLE NID/library pairs и исправлять только подтверждённые случаи.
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
