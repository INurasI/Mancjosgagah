# BUILD_HISTORY.md — история сборок

| Дата | Версия | Commit | Результат | APK | Тестирование |
|---|---|---|---|---|---|
| 2026-12-09 | 0.0.0 (фундамент) | — | Инструменты + память, без APK | — | Unit-тесты инструментов: PASS |
| 2026-12-10 | Stage 2 gate | c6bd6e0 | Строгий PPU/SPU гейт PASSED (run 48472986586); APK ещё нет | — | Unit 69/69; CLI verifier 36 NID; Recomp SUCCESS |
| 2026-12-10 | 0.1.0-beta1 (Этап 3) | 4ef3e04 | Первый зелёный Stage 3 CI (run 48510711091): lift по свежей сертификации b7a921e, NDK arm64 libmain.so, подпись + zipalign OK | Release `beta-4ef3e04d87` (app-release.apk, 95.8 MB); artifact ice-age3-apk-48510711091 | Unit 69/69; overlay replay sha-точен; host syntax-check android_main.cpp; запуск на устройстве НЕ проверялся |
| 2026-12-10 | 0.1.0-beta1 (Этап 6) | 534c690 | Зелёный Stage 3 (run 48528092388): +TouchControls, cellPad touch-оверлей, редактор раскладки | Release `beta-534c690eaf` | Unit 69/69; overlay replay; харденed дискавери |
| 2026-12-10 | 0.1.0-beta1 (Этапы 7–8) | b243342 | Зелёный Stage 3 (run 48536836320): +Saves, +LauncherActivity (настройки/диагностика), манифест launcher | Release `beta-b243342738` | Unit 69/69; javac CI; запуск на устройстве НЕ проверялся |
| 2026-12-10 | 0.1.0-beta1 (Этап 4) | fe7cd58 | Зелёный Stage 3 (run 48540204609): +PS3RECOMP_RSX_VULKAN=ON — Vulkan-бэкенд собран в libmain.so | Release `beta-fe7cd58113` | Unit 69/69; запуск/рендер на устройстве НЕ проверялись |
| 2026-12-10 | 0.1.0-beta1 (Этап 5) | af4c5bb | Зелёный Stage 3 (run 48547000290): +cellAudio background-drop overlay — 5 SDK-оверлеев итого | Release `beta-af4c5bb737` | Unit 69/69; overlay replay; запуск/звук на устройстве НЕ проверялись |
| 2026-12-11 | 0.1.0-beta2 (Runtime SDK = путь C) | 7cc3d07 | Зелёный Stage 3 (run 48702965596): гибрид — lift на пине e85647a3 (Recomp-гейт/сертификат без изменений), Android-рантайм из форка soyjxck @7c346c0a: SDL3 3.4.22 + glslang vulkan-sdk-1.4.363.0 (ENABLE_OPT=ON), Vulkan-движок rsx_vulkan_engine, fiber aarch64, SDL3-пад/аудио, cellPad_set_host_input, API 31/minSdk 31, c++_shared+libc++_shared.so; verified HLE-оверлеи (11 файлов) + cellOvis compat применяются к форку по sha | Release `beta-7cc3d07435` (app-release.apk, 105 223 440 B) | Unit 69/69; overlay replay: lift → 4b384758 + 36 NID на пине, runtime-таргет → 13 пост-ша на форке; ABI-дифф генерата (externs/function_table/ppu_hle_nids) идентичен; host syntax-check android_main.cpp (SDL3); запуск/рендер на устройстве НЕ проверялись (D3 открыт) |
| 2026-12-11 | 0.1.0-beta2 (RAII-фиксы) | b20cacf | Зелёный Stage 3: тач-оверлей FPS (IA3_FPS), редактор раскладки (touch_layout.json), knobs RSX_SCALE/PS3_AUDIO_BUF_MS | Release `beta-b20cacf210` | Unit 69/69; запуск на устройстве НЕ проверялся |
| 2026-12-11 | 0.1.0-beta2 (ISO на месте) | 33e26d7 | Зелёный Stage 3: ISO устанавливается «на месте» (файлы игры остаются в files/game), root cause чёрного экрана — PS3_VFS_ROOT без дефолта | Release `beta-33e26d7ce9`; скриншот меню подтверждён пользователем | Unit 69/69; device: игра запускается, экран боком (D3b) |
| 2026-12-11 | 0.1.0-beta2 (rotation backend) | 8d7f954 | Stage 3 SUCCESS (run 48781399018), но патч поворота ушёл в НЕактивный rsx_vulkan_backend.c (vtable); экран остался боком; звук пропал (см. BUGS B-005/B-006) | Release `beta-8d7f954e91` | Unit 69/69; device feedback: экран түзелмеген, дыбыс жоқ |

> Заполнять после каждой сборки: версия, commit hash, дата, результат,
> ссылка на APK (GitHub Release/Artifact), сведения о тестировании.
> Игровые файлы в Releases не публикуются без отдельного разрешения пользователя.
