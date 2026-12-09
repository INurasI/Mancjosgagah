# mid.md — техническая память проекта

## 1. Состояние (2026-12-09)

Проект находится на активной ветке `arena/4393ab81-mancjosgagah`. Последний завершённый
Recomp run `48298065667` на `ceefced7878175fc9ec1fd1acc7cb63314e3dcd7` успешно скачал ISO,
прошёл Stage 1 и SELF setup, затем выполнил Stage 2, который завершился FAIL. Metadata-only
artifact (16,604 bytes) создан; check-run annotations доступны, но `gh run download` и logs
endpoint в sandbox завершились `EOF` на signed artifact-storage host. Title ID/регион/версия/
SHA-256 из полного JSON/Markdown не изучены. ISO и игровые бинарники не сохраняются в Git.

**Этап 0:** аудит upstream-проектов и базовая инфраструктура созданы.
**Этап 1:** фактический шаг анализа завершился успешно; точные метаданные ещё нужно
перенести из Actions artifact в compatibility profile.
**Этап 2:** последний run завершился FAIL: EBOOT 15 556 TODO и потерянное продолжение
`0x0067C348`; 42 PPU HLE NID/dependency edges не разрешены. SPU inventory прошёл (2/2
registered, complete). Статическая рекомпиляция не доказывает запуск/проходимость игры;
Runtime/APK отсутствуют.

Run `48298065667` сгруппировал 15 556/15 556 TODO-кодировок; крупнейшие families:
`op00:10531`, `op11:634`, `op09:444`, `op01:401`, `op16:351`, `op05:349`,
`op3F_xo3AC:311`, `op06:278`, `op3F_xo3C0:226`, `op3F_xo3C8:122`, `op3F_xo2CA:75`,
`op3F_xo3A6:69`. Пinned decoder comparison установил только кодовый путь fallback, не
валидность/семантику actual words; сырые words в artifacts/annotations не попадали.
Старый mnemonic regex не включал `?`, из-за чего sentinel names `rld??`, `ld?`, `std?`
отображались усечённо.

Текущие изменения добавляют address только во временный TODO marker, считают optional
Capstone reference decode per opcode family и агрегируют distinct/zero/max-repeat counts;
в report останутся только агрегаты, не raw words/addresses/C/C++. Capstone — подсказка, gate
не меняется. Новый реальный run с этим измерением ещё не запускался.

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

Stage 1 и первый Stage 2 фактически запускались на ISO: Stage 1 прошёл, Stage 2 завершился FAIL. Дальнейшие этапы за строгим гейтом не начаты.

## 3. Структура и статус компонентов

| Компонент | Назначение | Статус |
|---|---|---|
| `tools/mega_download.py` | MEGA-клиент, проверка MAC, SHA-256 и манифест | Реальный ISO скачан в Actions run `48286866030`; бинарник удалён после run |
| `tools/iso_analyzer.py` | ISO9660, PARAM.SFO, структура/хеши модулей, выборочное извлечение | Реальный Stage 1 шаг прошёл; полный report artifact пока не прочитан из sandbox |
| `tools/recompile_game.py` | SELF/fSELF, PPU EBOOT, PRX-релокации, SPU pipeline | Реальный Stage 2 выполнялся; FAIL по PPU TODO/continuation и HLE dependencies |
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

1. По возможности изучить JSON/Markdown metadata из artifact `48298065667`; sandbox download
   завершился `EOF` на signed artifact-storage host, поэтому не придумывать Title ID/регион/версию/хеши.
2. Завершить проверку текущего расширения Capstone-reference diagnostic, затем push в текущую ветку;
   исследовать следующий real Recomp результат по opcode family, без публикации raw words.
3. Разобрать все 42 unresolved HLE NID/library pairs, подтвердить имена и семантику, реализовать
   корректные обработчики, затем повторно проверять EBOOT/PRX tables и все зависимости.
4. Устранить потерянное продолжение `0x0067C348`, проверить полный per-module inventory и
   перезапустить строгий `recomp_stats.py`; не менять критерии gate.
5. Только после подтверждённого Stage 2 начинать Android Runtime; затем Vulkan, аудио, ввод,
   сохранения, Launcher и QA на настоящем TECNO Spark Go 1.
