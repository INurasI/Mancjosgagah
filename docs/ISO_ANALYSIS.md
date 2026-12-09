# Отчёт по исходным файлам игры (Этап 1)

> Статус: **TBD** — ISO ещё не скачан в этой песочнице. Заполняется автоматически:
> `python3 tools/iso_analyzer.py game/*.iso --out docs/ISO_ANALYSIS.md --json-out iso-report.json`
> после запуска workflow «Recompilation (PPU/SPU)».

## Источник
- MEGA: `https://mega.nz/file/KgoUlabS#8_9KrxsvvZeORpbwDf0bAywd-I0RHBEMIek6w1ODh5c`
- Имя файла (со страницы MEGA): `Lednikovyj period 3 - E'ra dinozavrov (Russia).iso`
- Размер (со страницы MEGA): 4.11 GB
- SHA-256 ISO: TBD
- Дата скачивания: TBD

## Идентификация (из PARAM.SFO)
| Поле | Значение |
|---|---|
| Title ID | TBD |
| Регион | TBD (русская версия; BLUS/BLES — по факту) |
| Версия диска | TBD |
| Название | TBD |

## Структура ISO и модули
| Файл | Размер | SHA-256 | Тип |
|---|---|---|---|
| `PS3_GAME/USRDIR/EBOOT.BIN` | TBD | TBD | PPU SELF/ELF |
| PRX-модули | TBD | TBD | PPU PRX |
| SPU ELF | TBD | TBD | SPU |

## Выводы
- Необходимые файлы для рекомпиляции: TBD (не предполагать, что достаточно одного EBOOT.BIN).
- Decrypt-процесс: TBD (SELF → ELF через unfself/RPCS3 dump).
- Профиль совместимости: `compat/ice_age3_profiles.json` (обновить после анализа).
