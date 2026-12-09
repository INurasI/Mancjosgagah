# mid.md — техническая память проекта

## 1. Состояние (2026-12-09)

Проект работает на ветке `arena/4393ab81-mancjosgagah`, последний diagnostic commit —
`0d27d4617fd4d5c0d50caa88670b93814e23824a`. GitHub CI run `48311495513` прошёл.
Реальный Recomp run `48311495560` на этом commit загрузил ISO, прошёл Stage 1 и SELF setup,
но завершился FAIL на строгом Stage 2. Artifact metadata `ice-age3-analysis-48311495560`
(18 884 bytes, ID `16291451240`) доступна; ZIP в этом цикле не скачивался. Предыдущие
artifact downloads завершались `EOF` на signed storage host.

**Stage 2:** EBOOT `TODO=15556`, `failed_modules=1`, `functions=34537/26860`, `missing=0`;
42 PPU dependencies и 42 HLE handlers unresolved. SPU inventory: 2 candidates, 2 registered,
0 unsupported, `complete=True`. Строгий Stage 2 gate не пройден и не менялся.

**PPU aggregate:** `encoded=15556/15556`, `distinct=4018`, `zero=2665`, `max-repeat=2665`;
Capstone 5.0.7 распознал 108 из 15 556 TODO, не распознал 15 448. Это reference decode,
не доказательство валидности/семантики для PS3 PPU.

Check-run `148329546699` опубликовал 32/32 уникальные top family details двумя annotations
(длины сообщений 3447 и 1157 символов; всего 18 annotations). Группы покрывают `14272` из
`15556` TODO; `1284` остаются вне top-32 деталей. В `op00` указано `attn:23`, из них 15
совпали с exact generic-QEMU reference pattern; это не подтверждает PS3 PPU semantics.
Сырые instruction words и addresses не публикуются и не сериализуются в manifest.

Commit `23ac27b` до этого вывел top-32 одной annotation, обрезанной GitHub на 4096 символах.
Commit `0d27d46` разбил summary на сообщения с ограниченной длиной; реальный ISO run подтвердил,
что все 32 family details видны. Локальные synthetic tests: 50/50 с Capstone и 50/50 без него;
они не являются проверкой игры. Никакой PPU semantics не менялось, strict gate не ослаблялся.
Runtime/APK/запуск игры не подтверждены.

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

Последний real run `48311495560` фактически скачал ISO, прошёл Stage 1/SELF setup и запустил Stage 2; строгий gate завершился FAIL. Дальнейшие этапы за gate не начаты.

## 3. Структура и статус компонентов

| Компонент | Назначение | Статус |
|---|---|---|
| `tools/mega_download.py` | MEGA-клиент, проверка MAC, SHA-256 и манифест | Реальный ISO скачан в Actions run `48311495560`; бинарник удалён после run |
| `tools/iso_analyzer.py` | ISO9660, PARAM.SFO, структура/хеши модулей, выборочное извлечение | Последний Stage 1 прошёл; metadata artifact создан, но ZIP в этом цикле не скачивался |
| `tools/recompile_game.py` | SELF/fSELF, PPU EBOOT, PRX-релокации, SPU pipeline | Последний real Stage 2 FAIL по 15 556 PPU TODO, continuation и HLE dependencies |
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

1. Для latest run создан metadata-only artifact `48311495560` (18 884 bytes); ZIP не скачивался.
   Если потребуется установить Title ID/регион/версию/hash, читать только JSON/Markdown metadata;
   не ожидать raw instruction words — manifest их намеренно не хранит.
2. Top-32 family diagnostics завершены и проверены на real ISO: check-run `148329546699`
   опубликовал все 32 группы в двух ограниченных annotations. Для оставшихся 1 284 TODO вне
   top-32 допустимы только дополнительные безопасные агрегаты; raw words/addresses не публиковать.
   Capstone/QEMU reference matching не является основанием менять PS3 PPU semantics.
3. Разобрать все 42 unresolved HLE NID/library pairs, подтвердить имена и семантику, реализовать
   корректные обработчики, затем повторно проверять EBOOT/PRX tables и все зависимости.
4. Продолжить расследование PPU continuation/inventory с безопасными diagnostics; перезапустить
   строгий `recomp_stats.py` после только подтверждённых исправлений. Не менять критерии gate.
5. Только после подтверждённого Stage 2 начинать Android Runtime; затем Vulkan, аудио, ввод,
   сохранения, Launcher и QA на настоящем TECNO Spark Go 1.
