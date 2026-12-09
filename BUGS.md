# BUGS.md — ошибки и ограничения

## Актуальные блокеры

### B-001. Metadata artifact Stage 1/2 не удалось скачать в sandbox
- **Факт:** Recomp run `48298065667` для commit `ceefced7878175fc9ec1fd1acc7cb63314e3dcd7` успешно прошёл ISO download и Stage 1; GitHub создал metadata-only artifact `ice-age3-analysis-48298065667` (16,604 bytes).
- **Ограничение:** `gh run download 48298065667` завершился `EOF` при переходе на signed artifact-storage host. GitHub API metadata и check-run annotations доступны, но ZIP с `iso-report.json`/`recompile-manifest.json` локально не получен. Title ID, регион, версия и SHA-256 из полного отчёта поэтому не перенесены в `compat/`.
- **Следующий шаг:** при доступе к JSON/Markdown скачать только metadata artifact; игровые бинарники и generated C/C++ не скачивать/публиковать.

### B-002. Строгий Stage 2 провален на PPU-лифтинге
- **Факт:** Recomp run `48298065667` дошёл до Stage 2, но завершился FAIL. EBOOT: 15 556 TODO (`.word: 15 216`, `rld: 40`, `vmx_x531: 19`, `vmx_x35: 13`, `ld: 8`, `std: 7`), потерянное продолжение `0x0067C348`; один PPU-модуль завершился с ошибкой. Строгий gate не менялся.
- **Наблюдение:** Actions сообщил `encoded=15556/15556`; largest opcode families: `op00:10531`, `op11:634`, `op09:444`, `op01:401`, `op16:351`, `op05:349`, `op3F_xo3AC:311`, `op06:278`, `op3F_xo3C0:226`, `op3F_xo3C8:122`, `op3F_xo2CA:75`, `op3F_xo3A6:69`. Это агрегаты, не сырые instruction words.
- **Сопоставление с pinned `ppu_disasm.py`:** `op00`, `op09`, `op01`, `op05`, `op06` и `op16` (hex family names) не имеют отдельного major-opcode decode branch и уходят в `.word`; `op11` соответствует primary opcode 17 и декодируется как `sc` только при установленном bit 30, прочие кодировки также идут в `.word`. Для `op3F_xo*` значения XO `3AC/3C0/3C8/2CA/3A6` отсутствуют в двух таблицах `fp_a`/`fp_x`, поэтому decoder выдаёт `.word`. `op04` VMX fallbacks оформлены как `vmx_x...`. Это подтверждает путь к TODO в закреплённом decoder, но **не** доказывает, что конкретные слова из ISO являются исполняемыми ISA-инструкциями: полный artifact недоступен, а сами words отчёт не публикует.
- **Уточнение метрик:** прошлый TODO-mnemonic regex не включал `?`, поэтому исходы `rld??`, `ld?`, `std?` были показаны лишь как `rld`, `ld`, `std`. Закреплённый decoder явно использует эти sentinel-названия для нераспознанных subopcode/DS-form вариантов; старые агрегаты сами по себе не подтверждают требуемую семантику.
- **Диагностическое продолжение:** инструмент теперь добавляет адрес только во временный TODO-комментарий, считает Capstone reference decode по одному слову и агрегирует `distinct/zero/max-repeat` без раскрытия слова; manifest/annotation сохраняют только mnemonic/family/shape counts, без raw words, адресов и C/C++. Capstone — классификационная подсказка, не доказательство семантики, и не влияет на gate. Новый реальный прогон с этой расширенной диагностикой ещё не получен.
- **SPU:** inventory сообщил `candidates=2`, `registered=2`, `unsupported=0`, `complete=True`; SPU не был причиной FAIL.
- **Следующий шаг:** по следующему Capstone-by-family результату и адресной/контекстной проверке подтверждать только конкретные valid opcodes, затем менять decoder/lifter с синтетическим тестом и повторным полным Stage 2. Не подавлять TODO и не ослаблять gate.

### B-003. Не найдены HLE-обработчики для 42 PPU NID
- **Факт:** в `48298065667` не разрешились 42 уникальных HLE NID и 42 PPU dependency edges.
- **Неразрешённые пары из annotation:**
  - `cellGcmSys`: `15BAE46B`, `3A33C1FD`
  - `cellL10n`: `2AD091C6`, `A298CAD2`, `CC1633CC`
  - `cellPamf`: `28B4E2C1`
  - `cellResc`: `0D3C22CE`
  - `cellSail`: `0247C69E`, `0D0C2F0C`, `17932B26`, `1872331B`, `18B4629D`, `3A2D806C`, `44A20E79`, `47632810`, `4AE979DF`, `4CC54F8E`, `5783A454`, `752F8585`, `76488BB1`, `7EB8D6B5`, `9553AF65`, `A37FED15`, `C044FAB1`, `C2D90EC9`, `D1462438`, `D1D55A90`, `DDEBD2A5`, `EEC22809`, `F25F197D`, `FFD58AA4`
  - `cellSysutil`: `3E22CB4B`, `4DD03A4E`
  - `sceNpTrophy`: `48BD97C7`
  - `sysPrxForUser`: `24A1EA07`, `2C847572`, `350D454E`, `42B23552`, `744680A2`, `8461E528`, `96328741`, `AFF080A4`
- **Следующий шаг:** сопоставить NID с символами и реализовать подтверждённое поведение обработчиков. Пустые заглушки/фиктивный `CELL_OK` запрещены; пока хотя бы один import не разрешён, Stage 2 остаётся FAIL.

### B-004. Реальная полнота PPU exports/imports ещё не подтверждена по полному JSON
- **Факт:** run `48298065667` построил inventory из 183 PPU dependency edges, включая 42 unresolved. Annotation не показывала отдельного blocker по table parsing, но полный manifest недоступен из sandbox.
- **Следующий шаг:** при доступе к metadata artifact проверить completeness flags EBOOT exports, PRX imports/exports и релокаций по каждому модулю; не делать вывод о PASS только по annotations.

### B-005. Android Runtime/Vulkan/аудио/управление/сохранения/Launcher не реализованы
- **Факт:** в `android/` только описание; Runtime, Gradle-проект и APK отсутствуют.
- **Последствие:** Android-интеграция закрыта за Stage 2. Build/QA workflows fail-closed и не должны выдавать ложный PASS.

### B-006. Производительность на TECNO Spark Go 1 не измерена
- **Факт:** нет целевой сборки/устройства и замеров FPS, Frame Time, CPU/RAM.
- **Последствие:** нельзя обещать 60 FPS или играбельность.

### B-007. Stage 2 не доказывает запуск или проходимость игры
- **Факт:** даже строгий Stage 2 gate проверяет статическую генерацию и полноту инвентарей; он не запускает игру на Runtime/RSX.
- **Следующий шаг:** после успешного Stage 2 отдельно собирать Runtime, запускать игру, фиксировать функциональные результаты и проводить QA на устройстве.

## Проверенные исправления/границы

- MEGA Secret `MEGA_LINK` уже используется workflow: run `48298065667` прошёл проверку приватной ссылки и загрузку ISO. Ссылка/ключ не должны попадать в config, публичные inputs, логи или артефакты.
- `recomp_stats.py` требует фактический manifest PPU/SPU/HLE и полный dependency graph; неизвестные NID, неполные inventory, unlinked cross-module imports и ошибки pipeline дают FAIL.
- EBOOT/PRX imports/exports сверяются с таблицами закреплённого ELF parser; synthetic fixtures проверяют логику, но не подтверждают её для всех структур Ice Age 3.
- Ранее `48286866024` (CI на commit `d84bceb`) и `48298065856` (CI на `ceefced`) прошли. Локальные тесты инструментов после текущих диагностических изменений: **48/48 PASS**, с Capstone установленным и без него; `py_compile`, `git diff --check`, action schema validator, YAML/shell и embedded Python syntax — PASS.

> Stage 2 остаётся FAIL. Полный manifest/JSON artifact не был загружен в sandbox; нового прогона с opcode fingerprint ещё нет. Полный PPU/SPU PASS, Android APK и игровой PASS не подтверждены.
