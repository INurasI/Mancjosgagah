# mid.md — техническая память проекта

## 1. Состояние (2026-12-09)

Проект находится на ветке `arena/4393ab81-mancjosgagah`. Фундамент отправлен
в GitHub коммитом `aca4b4e`; конвейер загрузки/анализа/гейта обновлён и локально
проверен (36 unit-тестов; CI прошёл), но recomp workflow остановился на проверке Secret `MEGA_LINK` до загрузки и анализа ISO.

**Этап 0:** аудит трёх ориентировочных проектов и базовая инфраструктура созданы.
**Этап 1:** не завершён — игровой ISO пока не скачан/не разобран в Actions.
**Этап 2:** не запускался на бинарниках Ice Age 3; статическая рекомпиляция, Runtime
и APK отсутствуют. Локальные синтетические тесты не считаются доказательством
совместимости игры.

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

Пока ни один этап после unit-тестов не подтверждён на настоящем ISO.

## 3. Структура и статус компонентов

| Компонент | Назначение | Статус |
|---|---|---|
| `tools/mega_download.py` | MEGA-клиент, проверка MAC, SHA-256 и манифест | Локальные тесты; реальная загрузка ещё не запускалась |
| `tools/iso_analyzer.py` | ISO9660, PARAM.SFO, структура/хеши модулей, выборочное извлечение | Синтетический ISO-тест; реальный диск ещё не проверен |
| `tools/recompile_game.py` | SELF/fSELF, PPU EBOOT, PRX-релокации, SPU pipeline | Реальный запуск ещё не выполнен |
| `tools/recomp_stats.py` | Проверка реального `recompile-manifest.json` | Unit-тесты PASS; никакого игрового PASS пока нет |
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
  тестовые fixtures покрывают этот путь, но реальный binary/manifest игры не запускался.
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

1. Запустить/push-trigger workflow `Recompilation (PPU/SPU)` и посмотреть, скачивается ли MEGA ISO.
2. Если ISO-анализ завершился: записать подтверждённые Title ID/регион/версию/хеши.
3. Проверить расшифровку EBOOT и всех PRX; изучить полный список ошибок/unsupported.
4. Считать `recomp_stats.json`; при любом FAIL — зафиксировать фактическую причину, не обходить гейт.
5. Только после подтверждённого Stage 2 начинать Android Runtime; затем Vulkan, аудио, ввод,
   сохранения, Launcher и QA на настоящем TECNO Spark Go 1.
