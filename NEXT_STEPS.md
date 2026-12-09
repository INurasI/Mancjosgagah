# NEXT_STEPS.md — ближайшие задачи

## Задача 1. Зафиксировать реальные metadata ISO (Этап 1)
- **Статус:** последний реальный Recomp run `48311495560` прошёл загрузку ISO, `Анализ ISO (Этап 1)` и SELF setup; Stage 2 запускался и завершился FAIL.
- **Ограничение:** для latest run создан metadata-only artifact `ice-age3-analysis-48311495560` (18 884 bytes, ID `16291451240`), но в этом цикле ZIP не скачивался. Предыдущие artifact downloads завершались `EOF` на signed storage host. Title ID, регион, версия и SHA-256 полного `iso-report.json` не перенесены в `compat/`/репозиторий.
- **Raw words:** manifest намеренно сохраняет только агрегаты; raw PPU words в report не сериализуются. Artifact содержит только JSON/Markdown metadata, не instruction words.
- **Действие:** при восстановлении artifact storage прочитать только JSON/Markdown metadata. Не скачивать/публиковать ISO, SELF, PRX или generated C/C++ игры.

## Задача 2. Закрыть реальные Stage 2 PPU/HLE блокеры
- **Статус:** последний real run `48311495560` завершился FAIL: EBOOT `TODO=15556`, один failed PPU module, `functions=34537/26860`, `missing=0`, `42` unresolved HLE/dependency records. SPU inventory `2/2 registered`, `unsupported=0`, `complete=True`.
- **Подтверждённая диагностика:** Capstone 5.0.7 распознал `108/15556`, не распознал `15448`; global shape `distinct=4018`, `zero=2665`, `max-repeat=2665`. Check-run `148329546699` опубликовал все 32 top family в двух annotations (message lengths `3447` и `1157`, обе ниже 4096). Семейства представляют `14272` TODO; ещё `1284` находятся вне top-32 details. Сводки не содержат raw instruction words или адресов.
- **Подтверждённый `attn` counter:** Capstone aggregate показывает `attn:23` в `op00`, а exact generic-QEMU pattern counter — 15 совпадений. Ни Capstone recognition, ни совпадение с generic QEMU не доказывают поддержку/семантику PS3 PPU; код не менял PPU semantics.
- **История annotation fix:** run `48310144494` на commit `23ac27b` показал, что единое сообщение top-32 обрезается на 4096 символах. Commit `0d27d46` разбил детали на две ограниченные annotations; реальный run подтвердил, что все 32 группы теперь видны.
- **Текущие блокеры:** 42 unresolved dependencies и 42 unresolved HLE NIDs сохраняются. Только после authoritative подтверждения PPU instruction semantics и HLE поведения менять реализации; placeholders/фиктивный `CELL_OK` запрещены.
- **Проверки:** CI run `48311495513` успешен; локальные synthetic tests `50/50` с Capstone и `50/50` без него. Synthetic results не являются проверкой игры. Строгий Stage 2 gate не ослаблялся и остаётся FAIL.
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
