# Android-часть (Этапы 3, 6, 7, 8)

> Статус: **за гейтом рекомпиляции** (D3). Полноценная Android-интеграция начинается
> только после подтверждения полноты PPU/SPU в `tools/recomp_stats.py` (Этап 2).

## Что будет здесь
- `app/` — Launcher (Kotlin/Java): обложка, выбор ISO через SAF (Direct ISO Access,
  64-bit offsets, ≥7 GB), проверка файлов, настройки (Performance/Balanced/Quality,
  Render Scale 100/85/75/50%, FPS 30/45/60/∞, VSync, Dynamic Resolution),
  сенсорный оверлей (кнопки + стик, настраиваемая раскладка), сохранения, FPS-монитор,
  диагностика, проверка обновлений GitHub Releases (с подтверждением).
- `build_so.sh` / `build_apk.sh` — NDK-сборка `libmain.so` (arm64-v8a) и APK.
  Ориентир: `demons-souls-recomp/android/` (SDL2, Vulkan, `-ffp-contract=off`).

## Целевое устройство
TECNO Spark Go 1: ARM64, Android 14 Go Edition, 3 GB RAM. См. `docs/TECH_PLAN.md`.
