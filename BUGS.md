# BUGS.md — ошибки и ограничения

## Актуальные блокеры

### B-001. Metadata artifact Stage 1/2 не удалось скачать в sandbox
- **Факт:** Реальный Recomp run `48303427064` на commit `995f06de0e6facdd3e826da6a08ada1f75f1687e` прошёл ISO download и Stage 1; создан metadata-only artifact `ice-age3-analysis-48303427064` (18 793 bytes, artifact ID `16284873696`, digest `sha256:3c7d26b501994bbd8ec013baa91b8c7f64f2ec3518c8587a6c30d91c9088117a`).
- **Ограничение:** `gh run download 48303427064` завершился `EOF` при переходе на signed artifact-storage host. GitHub API metadata и check-run annotations доступны, но ZIP с `iso-report.json`/`recompile-manifest.json` локально не получен. Title ID, регион, версия и SHA-256 ISO из полного отчёта поэтому не перенесены в `compat/`.
- **Raw words:** по коду `scan_lift_output()` manifest сохраняет агрегаты (семейства, мнемоники, counts), но не список instruction words; workflow загружает JSON/Markdown отчёты, а не generated C/C++. Поэтому точные PPU words нельзя извлечь из этого artifact даже при успешном скачивании ZIP.
- **Следующий шаг:** если доступ к artifact storage восстановится, скачать только metadata JSON/Markdown; игровые бинарники и generated C/C++ не скачивать/публиковать.

### B-002. Строгий Stage 2 провален на PPU-лифтинге
- **Факт реального прогона:** Recomp run `48303427064` на commit `995f06de0e6facdd3e826da6a08ada1f75f1687e` прошёл ISO download, Stage 1 и SELF setup, затем завершился FAIL на Stage 2. Сводка: `functions=34537/26860`, `missing=0`, `failed_modules=1`, EBOOT `TODO=15556`; потерянное продолжение `0x0067C348`. TODO histogram: `.word:15216`, `rld??:40`, `vmx_x531:19`, `vmx_x35:13`, `ld?:8`, `std?:7`. Строгий gate не менялся.
- **Opcode families:** `encoded=15556/15556`; largest: `op00:10531`, `op11:634`, `op09:444`, `op01:401`, `op16:351`, `op05:349`, `op3F_xo3AC:311`, `op06:278`, `op3F_xo3C0:226`, `op3F_xo3C8:122`, `op3F_xo2CA:75`, `op3F_xo3A6:69`. Это агрегаты, не сырые instruction words.
- **Глобальный Capstone 5.0.7 reference decode:** распознано `108/15556`, не распознано `15448`; `distinct=4018`, `zero=2665`, `max-repeat=2665`. Нераспознанный Capstone word не доказывает, что кодировка reserved/invalid. Общая статистика не публикует raw words.
- **Доступные per-family annotations check-run `148301461646`:**

  | Family | TODO | distinct | zero | max-repeat | Capstone recognized / unrecognized | Распознанные mnemonic |
  |---|---:|---:|---:|---:|---:|---|
  | `op00` | 10 531 | 1 653 | 2 665 | 2 665 | 23 / 10 508 | `attn:23` |
  | `op11` | 634 | 236 | 0 | 111 | 0 / 634 | — |
  | `op09` | 444 | 248 | 0 | 15 | 0 / 444 | — |
  | `op01` | 401 | 284 | 0 | 20 | 0 / 401 | — |
  | `op16` | 351 | 250 | 0 | 49 | 0 / 351 | — |
  | `op05` | 349 | 253 | 0 | 9 | 0 / 349 | — |

- **Почему annotations показывают только шесть из 12 family details:** workflow-код перебирает top-12, но check-run API вернул ровно 10 `notice` annotations для шага: четыре общие сводки (PPU lifting, SPU inventory, opcode groups, encoding shape), затем первые шесть family details. Последующие `notice` для reference decode, HLE inventory и dependency inventory также отсутствуют. Это наблюдаемая граница публикации annotations, согласующаяся с лимитом в 10 notices на шаг; artifact с manifest не скачался, поэтому содержимое шести скрытых detail records отдельно не проверено. Остальные 85 из 108 глобально распознанных слов по этим annotations к семействам/mnemonic не привязываются.
- **Подтверждённый случай `attn:23`:** это именно aggregate Capstone 5.0.7 classification из `op00`, а не подтверждение поддержки/семантики PS3 PPU. Закреплённый QEMU `7223ad1c9ba358d5ead37c5b536061dfe2b3257c` содержит точный decode pattern `000000 00000 00000 00000 0100000000 0` (word `0x00000200`) в [`insn32.decode`](https://github.com/qemu/qemu/blob/7223ad1c9ba358d5ead37c5b536061dfe2b3257c/target/ppc/insn32.decode#L1629). Его [`trans_ATTN`](https://github.com/qemu/qemu/blob/7223ad1c9ba358d5ead37c5b536061dfe2b3257c/target/ppc/translate/misc-impl.c.inc#L149-L156) вызывает helper только для `TARGET_PPC64 && !CONFIG_USER_ONLY`; [`HELPER(attn)`](https://github.com/qemu/qemu/blob/7223ad1c9ba358d5ead37c5b536061dfe2b3257c/target/ppc/tcg-excp_helper.c#L442-L450) проверяет model-specific `check_attn`/HID0 и затем вызывает checkstop либо поднимает hypervisor-emulation/invalid exception. Это generic system-emulator path, не доказательство семантики PS3 PPU.
- **Сопоставление не завершено:** локальный smoke-test Capstone 5.0.7 распознал `0x00000200` и `0x00000201` как `attn`, тогда как QEMU pattern фиксирует только `0x00000200`. Raw words 23 игровых TODO в manifest/artifact не сериализуются, поэтому их нельзя проверить по QEMU pattern; скачивание artifact этого run также вернуло `EOF`. Никакую PPU semantics не меняли.
- **Pinned `ppu_disasm.py`:** `op00`, `op09`, `op01`, `op05`, `op06` и `op16` не имеют отдельного major-opcode decode branch и идут в `.word`; `op11` — primary opcode 17, `sc` распознаётся только при установленном bit 30; указанные `op3F_xo*` отсутствуют в `fp_a`/`fp_x` и дают `.word`; неизвестные op4 VMX XOs отображаются как `vmx_x...`. Это подтверждает путь fallback, но не доказывает ISA-valid encoding или нужную игровую семантику.
- **Следующий диагностический шаг:** diagnostic-only изменение уже сделано локально: top-12 per-family details идут одной агрегированной annotation, а manifest включает только общий/per-family счётчик exact matches с generic QEMU word `0x00000200`. Изменение ещё не проверено на real ISO; после push подтвердить, что run публикует все 12 групп и pattern count. Не публиковать raw words/addresses/generated C/C++; не менять PPU semantics без подтверждения и не ослаблять gate.
- **SPU:** annotation run `48303427064` сообщил `candidates=2`, `registered=2`, `unsupported=0`, `complete=True`, `no_candidates_confirmed=False`; SPU не был причиной FAIL.

### B-003. Не найдены HLE-обработчики для 42 PPU NID
- **Факт:** real run `48303427064` подтвердил 42 уникальных unresolved HLE NID и 42 unresolved PPU dependency records. Текущая check-run annotation показывает те же 42 library/NID pairs, что и предыдущий run.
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
- **Факт:** run `48303427064` зафиксировал один failed PPU module и 42 unresolved dependency records. Check-run annotations не показывают отдельного blocker по таблицам, но полный manifest недоступен из sandbox; per-module completeness flags, общий edge inventory и детали релокаций не перепроверены.
- **Следующий шаг:** если metadata artifact станет доступен, проверить completeness flags EBOOT exports, PRX imports/exports и релокаций по каждому модулю; не делать вывод о PASS только по annotations.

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

- MEGA Secret `MEGA_LINK` уже используется workflow: последний real run `48303427064` прошёл проверку приватной ссылки и загрузку ISO. Ссылка/ключ не должны попадать в config, публичные inputs, логи или артефакты.
- `recomp_stats.py` требует фактический manifest PPU/SPU/HLE и полный dependency graph; неизвестные NID, неполные inventory, unlinked cross-module imports и ошибки pipeline дают FAIL.
- EBOOT/PRX imports/exports сверяются с таблицами закреплённого ELF parser; synthetic fixtures проверяют логику, но не подтверждают её для всех структур Ice Age 3.
- GitHub CI run `48303427104` на commit `995f06d` прошёл до последней diagnostic-only доработки. После объединения family annotation и добавления generic-QEMU pattern counter локальные synthetic tests: **50/50 PASS** с Capstone и **50/50 PASS** без него; `py_compile`, `git diff --check`, action schema validator, YAML/shell, embedded Python syntax и synthetic workflow-annotation check также прошли. Новый real run ещё ожидается; strict gate не менялся.

> Актуальный real Stage 2 run `48303427064` завершился FAIL; metadata artifacts `48301655900` и `48303427064` не удалось скачать из sandbox. Из run `48303427064` доступны только API metadata/annotations и агрегаты. Полный PPU/SPU PASS, Android APK и игровой PASS не подтверждены.
