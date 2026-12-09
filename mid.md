# mid.md — подробная техническая память проекта

## 1. Текущая архитектура (факт на 2026-12-09)

Репозиторий `INurasI/Mancjosgagah` (публичный) создан с нуля; в нём только фундамент:
память проекта, инструменты (MEGA-загрузчик, анализатор ISO, статистика рекомпиляции),
конфигурация игры, профили совместимости и GitHub Actions. Игрового кода и APK пока нет —
это честное состояние, а не пропуск этапа.

```
MEGA (ISO 4.11 GB, русская версия)
  └─ tools/mega_download.py ──→ game/*.iso (+ manifest.json, кэш по SHA-256)
        └─ tools/iso_analyzer.py ──→ docs/ISO_ANALYSIS.md + iso-report.json
              └─ ps3recomp (PPU/SPU lifter) ──→ recompiled/ (C/C++)
                    └─ tools/recomp_stats.py ──→ recomp-stats.json (гейт полноты)
                          └─ [гейт пройден] Android Runtime + Vulkan → APK (arm64-v8a)
```

## 2. Структура исходников (целевая)

| Модуль | Назначение | Статус |
|---|---|---|
| `tools/` | Загрузка MEGA, анализ ISO, статистика, тесты | ✅ готовы (Этап 0–1) |
| `config/game.json` | Ссылка MEGA, имя файла, целевое устройство | ✅ |
| `compat/` | Профили совместимости (Title ID, хеши, модули) | ⚠️ шаблон, заполняется после Этапа 1 |
| `android/` | Launcher, SAF, оверлей управления, настройки | 🔒 за гейтом рекомпиляции |
| `runtime/` | PPU/SPU Runtime, syscalls/HLE, RSX→Vulkan, аудио | 🔒 за гейтом рекомпиляции |
| `recompiled/` | Сгенерированный C/C++ (артефакт Actions, не в Git) | ⏳ генерируется в CI |

## 3. Зависимости и инструменты

- **Рекомпиляция**: `ps3recomp` (MIT) — `tools/ppu_loader.py`, `ppu_lifter.py`,
  `spu_lifter.py`, `find_functions.py`, `prx_analyzer.py`, `unfself.py`, `nid_database.py`.
- **Android-ориентир**: `demons-souls-recomp` (MIT) — `android/build_so.sh` (NDK arm64-v8a,
  `libmain.so`), SDL2, Vulkan (`PS3RECOMP_RSX_VULKAN=ON`), `-ffp-contract=off`.
- **Графический ориентир**: `Resistance2Port` (MIT, RPCS3-патч GPL-2.0) — RSX/Vulkan,
  FSR, launcher. Использовать идеи, не копировать целиком.
- **MEGA**: MEGAcmd (приоритет) → `megapy` (pip) → прямой MEGA API. См. `docs/MEGA_DOWNLOAD.md`.
- **Сборка**: CMake + Ninja + Android NDK, GitHub Actions (public repo → бесплатные runners).

## 4. Важные технические решения

- D1: Основа рекомпиляции — `ps3recomp` как submodule/пин, а не форк всего кода (см. DECISIONS.md).
- D2: MEGA — единственное основное хранилище; Google Drive не используется.
- D3: Android-часть не начинается до гейта полноты PPU/SPU (см. TECH_PLAN.md).
- D4: ISO не копируется в APK и не хранится в Git; в CI — Actions Cache/Artifacts.
- D5: Целевое устройство — TECNO Spark Go 1 (3 GB RAM): Render Scale, Dynamic Resolution,
  профили Performance/Balanced/Quality обязательны.

## 5. Особенности PS3 Runtime (что учесть)

- PPU: PowerPC 64-bit + VMX/AltiVec; SPU: 6× 128-bit SIMD, 256 KB local store, DMA (MFC).
- LV2: ~300+ syscalls; PRX-модули с импортами/экспортами по NID.
- RSX: cellGcm → RSX → Vulkan (шейдеры VP/FP, текстуры, tiling, render-to-texture).
- EBOOT.BIN обычно SELF (шифрованный) → нужен decrypt (unfself / RPCS3 dump) до лифтинга.
- Один EBOOT.BIN, скорее всего, недостаточен: нужны PRX/SPU из `PS3_GAME/USRDIR`.

## 6. Особенности Android

- ABI `arm64-v8a`, minSdk 29+ (целевое Android 14 Go), NDK toolchain, 16 KB page alignment.
- SAF: persistable URI permission, random access, 64-bit offsets, большие ISO (≥7 GB).
- Vulkan обязателен; OpenGL — только fallback, если Vulkan недоступен.
- Память 3 GB: стриминг ресурсов, переиспользование буферов, контроль кэшей, обработка OOM.

## 7. Известные ограничения (на сейчас)

- ISO ещё не скачан и не проанализирован в этой песочнице (нет доступа к mega.nz из sandbox;
  скачивание выполняется в GitHub Actions). Title ID/регион/версия — TBD после Этапа 1.
- Полнота PPU/SPU-рекомпиляции неизвестна до запуска лифтера на реальном EBOOT.
- Android Runtime/Vulkan/аудио/управление/сохранения/лаунчер — не реализованы (за гейтом).
- Производительность на TECNO Spark Go 1 не измерена и не обещается.
