# Проверка аудио-модуля PDG3Android (что проверено здесь, что нет)

Дата проверки: 2026-12-09, песочница Linux x86_64, gcc.

## Проверено
- Файлы `ps3recomp/libs/audio/{cellAudio.c,cellAudio.h,cellVoice.c,cellMic.c,audio_pace.h,audio_stretch.h}`
  в этом каталоге байт-в-байт совпадают с источником (коммит 199330a) — см. PROVENANCE.md.
- `tests/test_audio_pace.c` собирается и проходит: 8 из 8 (steady, cold, slower, faster, faster_pairs,
  stall, nodevice, bounds). Тест только про таймер/очередь пейсинга.

## Повторная проверка (после сброса песочницы)

Скрипт: `tools/audio_eval/verify_all.sh` (из корня репозитория, код 0 = всё прошло). Результаты:

- `test_audio_pace.c` (файл PDG3, без изменений): 8/8 ok, код 0.
- `test_voice_port_control.c` (полное дерево рантайма `soyjxck/ps3recomp @7c346c0a` + оверлеи Android,
  SDL3 `release-3.2.0`): 19 PASS, 0 FAIL, код 0.
- `test_audio_ring.c` (то же дерево): «3 sizes, 3 wraps each passed», код 0. Две правки только в копии
  внутри `build/scratch/` (не в репозитории): `MAP_NORESERVE` для 4 ГБ резервирования (хост с ~4 ГБ ОЗУ
  не выделяет его без флага) и заглушка `g_rsx_engine_frame`; линковка с
  `--unresolved-symbols=ignore-all`. Тест проверяет кольцо микшера без потока и устройства.
- `ci_audio_selftest.sh` на полном рантайме с оверлеями: код 0, `SELFTEST: PASS` дважды (очередь и
  часы, режим Android по умолчанию).
- `cellAudio.c` патченый (`patched_sha256 bc0fd047…`): `gcc -fsyntax-only` без и с `-D__ANDROID__` — код 0.
- `android/overlays/audio_boundary.h`: `gcc -fsyntax-only` без и с `-D__ANDROID__` — код 0.

## Ещё НЕ проверено

- Сравнение с `variant=none` (необработанная прошивка): у захвата `Uu.zip` в метаданных нет
  варианта сборки, поэтому «чище, чем без нашей обработки» не доказано для каждого порта.
- Игровое воспроизведение на Android и звук Drakengard 3 — нет ISO и устройства.
- Аудио-поведение Ice Age 3 этим модулем PDG3 не измерялось (модуль не подключён в основной сборке).
- Прослушивание «зззз» на устройстве — не делалось агентом; метрики захвата его не заменяют.

## Что это значит для «зззз» (важно)
Микшер делает: пейсинг по часам, свёртку каналов, обнуление прочитанного блока, клиппинг.
Он НЕ делает: склейку границ блоков, заполнение пропусков, сглаживание. Значения сэмплов берутся
как есть из кольца гостя. Наш дефект (границы блоков 256 сэмплов ломаются уже в данных гостя,
это видно в сыром захвате до обработки) этим модулем не устраняется. Поэтому «аудио работает»
в PDG3Android не переносится на нашу игру автоматически: нужно сравнение на нашем захвате.

## Measured on the user's capture (Uu.zip, audio_capture_mix.raw, 15.00 s)

Scripts: `tools/audio_eval/` (see its README).

| signal | boundary broken (>2x) | mid-block control | max ratio | grid-free clicks/s | HF proxy | centroid 4 s |
|---|---|---|---|---|---|---|
| capture (`variant` not recorded) | 39.04 % | 12.60 % | 56.83 | 1070.7 | 0.843 | 2658 Hz |
| PDG3 stretch, queue full (passthrough) | 39.04 % | 12.60 % | 56.83 | 1070.7 | 0.843 | 2658 Hz |
| PDG3 stretch, queue empty (forced 0.88x) | 13.59 % | 13.96 % | 11.18 | 710.5 | 0.697 | 2306 Hz |

Reading:
- The capture contains the defect: block boundaries are broken at 39 %, against 12.6 % mid-block.
- PDG3's `audio_stretch` does not remove block boundary steps. It only runs during queue underrun.
  When forced on, it lowers the metric, but the output is 13.6 % longer (speed 0.88x, about -2 semitones),
  and the HF proxy and spectral centroid drop (dulled sound). The sample-level click count falls only
  because the whole waveform is smoothed.
- Verdict: not cleaner than untouched output in a way that can be accepted. Not integrated.
- PDG3 `cellAudio.c` is a different implementation from base `58b026...`. It is not a drop-in fix.
- `ci_audio_selftest.sh` passes on the CI-applied runtime (`soyjxck @7c346c0a` + android-runtime overlays):
  5 s of non-silent audio, pause recovery PASS. This checks audibility, not click quality.
