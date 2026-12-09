# mid.md — техническая память проекта

## 1. Состояние (2026-12-09)

Проект находится на активной ветке `arena/4393ab81-mancjosgagah`. Последний реальный
Recomp run `48303427064` на commit `995f06de0e6facdd3e826da6a08ada1f75f1687e` прошёл
ISO download, Stage 1 и SELF setup, но strict Stage 2 завершился FAIL. GitHub CI run
`48303427104` на том же commit — success. Artifact `ice-age3-analysis-48303427064`
(18 793 bytes, ID `16284873696`) создан; `gh run download` завершился `EOF` на signed
artifact-storage host. Title ID/регион/версия/SHA-256 полного JSON/Markdown не изучены.
ISO и игровые бинарники не сохраняются в Git.

**Этап 0:** аудит upstream-проектов и базовая инфраструктура созданы.
**Этап 1:** фактический шаг анализа завершился успешно; точные метаданные ещё нужно
перенести из Actions artifact в compatibility profile.
**Этап 2:** EBOOT `TODO=15556`, потерянное продолжение `0x0067C348`, один failed PPU module;
`functions=34537/26860`, `missing=0`; 42 PPU HLE NID/dependency records unresolved.
SPU inventory: 2 candidates, 2 registered, 0 unsupported, `complete=True`. Полный Stage 2
PASS не достигнут. Runtime/APK/запуск игры отсутствуют.

Текущий aggregate: `encoded=15556/15556`; `distinct=4018`, `zero=2665`,
`max-repeat=2665`; Capstone 5.0.7 распознал 108/15 556, 15 448 unrecognized.
Top groups: `op00:10531`, `op11:634`, `op09:444`, `op01:401`, `op16:351`, `op05:349`,
`op3F_xo3AC:311`, `op06:278`, `op3F_xo3C0:226`, `op3F_xo3C8:122`, `op3F_xo2CA:75`,
`op3F_xo3A6:69`. Неинтерпретируемость Capstone не доказывает invalid/reserved.

Check-run `148301461646` опубликовал family details только для первых шести групп:

| Family | TODO | distinct | zero | max-repeat | recognized / unrecognized | mnemonic |
|---|---:|---:|---:|---:|---:|---|
| `op00` | 10 531 | 1 653 | 2 665 | 2 665 | 23 / 10 508 | `attn:23` |
| `op11` | 634 | 236 | 0 | 111 | 0 / 634 | — |
| `op09` | 444 | 248 | 0 | 15 | 0 / 444 | — |
| `op01` | 401 | 284 | 0 | 20 | 0 / 401 | — |
| `op16` | 351 | 250 | 0 | 49 | 0 / 351 | — |
| `op05` | 349 | 253 | 0 | 9 | 0 / 349 | — |

API содержит ровно 10 `notice` annotations: 4 общие сводки, затем эти 6 family details;
поздние reference/HLE/dependency notices не видны. Workflow перебирает до 12 семейств,
поэтому это согласуется с annotation ceiling на шаг, а не означает что анализа задано только
для шести. Остальные 85 из глобальных 108 recognized не распределяются по доступным details.

Подтверждённый mnemonic case: `op00`/Capstone `attn:23`. Generic QEMU commit
`7223ad1c9ba358d5ead37c5b536061dfe2b3257c` задаёт ATTN fixed pattern
`000000 00000 00000 00000 0100000000 0` = `0x00000200`. QEMU `trans_ATTN` переводит его
только для `TARGET_PPC64 && !CONFIG_USER_ONLY`; helper использует model-specific `check_attn`
(HID0) и checkstop/exception path. Capstone smoke-test распознал и `0x00000201` как `attn`,
но QEMU pattern последний bit фиксирует в 0. Raw words игры не присутствуют в manifest;
исходный aggregator хранит counters, а workflow artifact allow-list не включает generated C/C++.
Поэтому actual 23 words нельзя сравнить с QEMU pattern. Generic QEMU decode не доказывает
PS3 PPU semantics; PPU behavior не менялась, gate не ослаблялся.

Локальные synthetic tests для per-family версии: 48/48 с Capstone и 48/48 без него; они
проверяют диагностику и логику, не являются проверкой настоящего ISO. Real Recomp run
завершился FAIL.

После run `48303427064` диагностический workflow изменён: top-12 family details объединяются
в одну annotation, а `scan_lift_output()` считает aggregate exact matches слова `0x00000200`
с generic QEMU ATTN pattern (global и per-family). Raw words не публикуются; новый counter не
меняет gate/PS3 semantics. Новая версия локально прошла 50/50 synthetic tests с Capstone и без,
YAML/shell/embedded Python validation и synthetic inline-workflow check; реального run с ней
ещё нет.

## 2. Текущий конвейер

```
MEGA (публичный ISO, ссылка только в локальном env/GitHub Secret `MEGA_LINK`)
  └─ tools/mega_download.py
       ├─ MEGAcmd (если установлен)
       └─ mega.py==1.0.8 (AES-CTR + MEGA MAC; не сохранять сырой шифротекст API)
            └─ временный каталог Actions runner (ISO не кэшируется/не публикуется)
                 └─ tools/iso_analyzer.py
                      ├─ ISO9660/PVD, PARAM.SFO (реальный PSF entry layout)
                      ├─ SHA-256 ISO и EBOOT/PRX/SPU-кандидатов
                      └─ выборочное извлечение в runner temp
                           └─ инструменты SELF из закреплённого MIT checkout
                                └─ ps3recomp (PPU EBOOT + PRX relocations + SPU ELF)
                                     └─ tools/recomp_stats.py (строгий гейт)
                                          └─ Android-интеграция — только после PASS
```

Real run `48303427064` фактически скачал ISO, прошёл Stage 1/SELF setup и запустил Stage 2; строгий gate завершился FAIL. Дальнейшие этапы за gate не начаты.

## 3. Структура и статус компонентов

| Компонент | Назначение | Статус |
|---|---|---|
| `tools/mega_download.py` | MEGA-клиент, проверка MAC, SHA-256 и манифест | Реальный ISO скачан в Actions run `48303427064`; бинарник удалён после run |
| `tools/iso_analyzer.py` | ISO9660, PARAM.SFO, структура/хеши модулей, выборочное извлечение | Реальный Stage 1 прошёл; metadata artifact создан, но ZIP не скачался из sandbox |
| `tools/recompile_game.py` | SELF/fSELF, PPU EBOOT, PRX-релокации, SPU pipeline | Реальный Stage 2 выполнялся; FAIL по 15 556 PPU TODO, continuation и HLE dependencies |
| `tools/recomp_stats.py` | Проверка реального `recompile-manifest.json` | Строгий gate сработал и отказал; игрового PASS пока нет |
| `config/game.json` | Метаданные игры, имя файла, целевое устройство | URL/key удалены; Title ID/регион/версия TBD |
| `compat/` | Профиль конкретной версии Ice Age 3 | `pending-analysis` |
| `android/` | Будущая Android-обвязка | Только описание; за гейтом Stage 2 |
| `runtime/`, `recompiled/` | Runtime и сгенерированный игровой код | Не реализованы/не сохранены в Git |

## 4. Закреплённые внешние проекты

- `ps3recomp` (MIT): `sp00nznet/ps3recomp`, commit `e85647a33ce5f9391788f0e3f52ab395a7fe6a89`.
  Используем его `ppu_loader.py`, `ppu_lifter.py`, `lift_prx.py`, `build_spu_workloads.py`,
  HLE generator и Runtime в будущем. PRX-лифтинг не считается успешным при неизвестном
  типе релокации — `lift_prx.py` должен завершиться без ошибки.
- SELF-инструменты: `timboat/demons-souls-recomp`, commit
  `50e2e9afcb0e0219146a7e19fd2d0c149b75bd45` (MIT). Используются только
  `tools/fetch_keys.py` и `tools/decrypt_self.py`; ключи живут только на runner в
  файле с правами `0600`, не включаются в артефакт.
- `Resistance2Port`: графический ориентир; RPCS3-патч GPL-2.0 не используется как основа.
  Полная история аудита — `docs/AUDIT.md`; notices — `THIRD_PARTY_NOTICES.md`.

## 5. Гейт и интерпретация результатов

`recomp_stats.py` принимает только отчёт `recompile_game.py`. Для Stage 2 нужны:

- все обнаруженные PPU-модули и функции; 100% входных стартовых точек найдены в output;
- ноль PPU `TODO` инструкций, unsupported SPR, отсутствующих продолжений и
  внешних call/branch targets без функции;
- полный PPU import/EBOOT export/PRX export inventory, зависимости по library+NID разрешены,
  ни одного неоднозначного/неразрешённого или статически не связанного импорта;
- каждый внешний PPU NID сопоставлен с зарегистрированным upstream HLE handler;
- подтверждённые ET_EXEC/PRX-релокации;
- полный SPU inventory, все обнаруженные SPU-программы имеют статус `registered`;
- EBOOT/PRX export/import tables разбираются и cross-check-ятся закреплённым `elf_parser.py`;
  synthetic fixtures покрывают путь, и real run сформировал dependency edges, но полный JSON
  artifact не прочитан — per-module completeness flags ещё нужно проверить.
- ноль ошибок pipeline. Если SPU-код не найден, отсутствие SPU нельзя считать
  доказанным автоматически — гейт остаётся FAIL до отдельного подтверждения.

PASS этого инструмента, если когда-либо будет получен, подтверждает только
**статическую генерацию/проверки PPU/SPU**. Он не доказывает компиляцию Runtime,
запуск, работу графики/звука/HLE, прохождение уровней или FPS. Данные тестов игры
нельзя подменять синтетическими JSON-fixtures из unit-тестов.

## 6. Ограничения и целевое устройство

- TECNO Spark Go 1: ARM64, Android 14 Go Edition, 3 GB RAM, 64 GB storage.
- ISO остаётся внешним: не включать в Git, APK, Releases, Actions cache/artifacts;
  workflow загружает только отчёты/метаданные и очищает временные игровые файлы.
- Android 14 SAF/Direct ISO Access, persistable URI, 64-bit offsets, ISO ≥7 GB,
  без загрузки полного диска/всех ресурсов в RAM.
- Настройки Performance/Balanced/Quality, Render Scale/Dynamic Resolution должны
  реально влиять на игру; до реализации это не заявлять.
- Не обещать 60 FPS/полную совместимость без измерений и реального прохождения.

## 7. Следующие шаги

1. При восстановлении доступа скачать только JSON/Markdown artifact `48303427064`, чтобы перенести
   Title ID/регион/версию/hash; не ожидать raw instruction words — manifest намеренно их не хранит.
2. Объединить top-12 per-family diagnostics в одну aggregated annotation/summary: run `48303427064`
   опубликовал только первые шесть details из-за наблюдаемой границы в 10 `notice` annotations на шаг.
   Для подтверждённого `attn:23` можно добавить только aggregate exact-pattern-match count в будущем
   real run; raw words/addresses не публиковать и PPU semantics не менять.
3. Разобрать все 42 unresolved HLE NID/library pairs, подтвердить имена и семантику, реализовать
   корректные обработчики, затем повторно проверять EBOOT/PRX tables и все зависимости.
4. Устранить потерянное продолжение `0x0067C348`, проверить полный per-module inventory и
   перезапустить строгий `recomp_stats.py`; не менять критерии gate.
5. Только после подтверждённого Stage 2 начинать Android Runtime; затем Vulkan, аудио, ввод,
   сохранения, Launcher и QA на настоящем TECNO Spark Go 1.
