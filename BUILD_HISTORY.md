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

> Заполнять после каждой сборки: версия, commit hash, дата, результат,
> ссылка на APK (GitHub Release/Artifact), сведения о тестировании.
> Игровые файлы в Releases не публикуются без отдельного разрешения пользователя.
