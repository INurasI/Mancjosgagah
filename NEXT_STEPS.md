# NEXT_STEPS.md — ближайшие задачи

## Задача 1. Зафиксировать реальные metadata ISO (Этап 1)
- **Статус:** последний реальный Recomp run `48334334330` прошёл загрузку ISO, `Анализ ISO (Этап 1)` и SELF setup; Stage 2 запускался и завершился FAIL.
- **Ограничение:** для latest run создан metadata-only artifact `ice-age3-analysis-48334334330` (26 092 bytes, ID `16301955362`), но ZIP не скачивался. Предыдущие artifact downloads завершались `EOF` на signed storage host. Title ID, регион, версия и SHA-256 полного `iso-report.json` не перенесены в `compat/`/репозиторий.
- **Raw words/addresses:** diagnostics сохраняют агрегаты и counts, без raw PPU instruction words и sample address arrays; check-run annotations последнего прогона не содержат address-like tokens. Artifact ZIP не скачивался, поэтому его содержимое напрямую не проверялось.
- **Действие:** при восстановлении artifact storage прочитать только JSON/Markdown metadata. Не скачивать/публиковать ISO, SELF, PRX или generated C/C++ игры.

## Задача 2. Закрыть реальные Stage 2 PPU/HLE блокеры
- **Статус:** последний real run `48334334330` завершился FAIL: EBOOT `TODO=15556`, один failed PPU module, `functions=34537/26860`, `missing=0`, `42` unresolved PPU dependencies и `42` unresolved HLE handlers. SPU inventory `2/2 registered`, `unsupported=0`, `complete=True`.
- **Полный family coverage:** check-run `148411067680` подтвердил 584 buckets, `grouped-TODO=15556`, `module-TODO=15556`, `ungrouped-TODO=0`. 32 крупнейшие семьи имеют подробные агрегаты, ещё 552 отражены compact group/count списком; 6 family annotations длиной не более 3487 символов. Отдельная annotation показала symbol candidates всех 42 HLE imports (1 982 символа), но они остаются unresolved. Основные major-prefix суммы: `op00=10531`, `op3F=1810`, `op11=634`, `op09=444`, `op01=401`, `op16=351`, `op05=349`, `op13=321`, `op06=278`, `op04=178`, `op1F=102`; вместе с остальными prefix buckets дают все TODO.
- **Reference decode:** Capstone 5.0.7 распознал `108/15556`, не распознал `15448`; global shape `distinct=4018`, `zero=2665`, `max-repeat=2665`. В `op00` aggregate `attn:23`, generic-QEMU exact-pattern count — 15. Ни Capstone recognition, ни QEMU match не доказывают поддержку/семантику PS3 PPU; PPU semantics не менялись.
- **Без адресов:** metrics больше не сериализуют sample addresses для missing functions/continuations, а pipeline error сообщает только counts. Synthetic tests проверяют отсутствие raw address-like значений; API-проверка последнего real run нашла 0 address-like tokens в annotations. Strict gate продолжает проверять counts и не ослаблялся.
- **Текущие блокеры последнего реального run:** `48334334330` подтвердил 42 unresolved dependencies/HLE imports. Последующий source audit pinned `ps3recomp` обнаружил шесть уже wired context handlers, пропускавшихся generated-table-only checker; helper теперь добавляет только эти шесть после строгой проверки NID, handler body и runtime template wiring. Синтетическое сопоставление 42 известных pairs теперь даёт 6 handler / 36 unresolved, но нужен новый реальный run для подтверждения; два `_sys_process_*spawn` с generic `crt_ok` намеренно остаются unresolved. Остальные кандидаты не являются handlers.
- **Следующие проверяемые HLE шаги:** исправить/протестировать ABI `cellL10n` только после сверки RPCS3/PS3 API contract; отдельно изучить остальные NIDs. `tools/hle_nid_symbols.json` и `docs/HLE_NID_RESEARCH.md` содержат имена-кандидаты, не доказательство поведения. Не использовать пустые placeholders/фиктивный `CELL_OK` и не менять семантику без подтверждения.
- **Проверки последнего реального run:** CI `48334334159` успешен; local tests тогда были 56/56 с Capstone и без. Новый helper/тесты пока проверены только на синтетическом fixture и pinned source tree; они не являются новым ISO/Recomp run или игровым доказательством.
- **Действие по HLE:** rerun строгий Stage 2 с улучшенным учётом runtime registrations, затем расследовать только оставшиеся подтверждённые unresolved imports и реализовать доказанные ABI/поведение. Пустые заглушки и фиктивный `CELL_OK` запрещены.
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
