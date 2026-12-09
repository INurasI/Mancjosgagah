# PROGRESS.md — история прогресса

## 2026-12-09 — Этап 0: аудит + фундамент (выполнено)

**Что сделано:**
- Изучен пустой публичный репозиторий `INurasI/Mancjosgagah` (только `README.md`).
- Проведён аудит трёх проектов: `ps3recomp` (MIT), `demons-souls-recomp` (MIT),
  `Resistance2Port` (MIT + GPL-2.0 RPCS3-патч). Результаты — `docs/AUDIT.md`.
- Проверена ссылка MEGA: файл `Lednikovyj period 3 - E'ra dinozavrov (Russia).iso`,
  4.11 GB, публичная ссылка валидна (страница MEGA отдаёт имя и размер).
  Title ID/регион/версия — TBD до анализа ISO.
- Создана постоянная память: `AGENTS.md`, `mid.md`, `PROGRESS.md`, `NEXT_STEPS.md`,
  `DECISIONS.md`, `BUGS.md`, `TEST_RESULTS.md`, `BUILD_HISTORY.md`.
- Созданы инструменты: `tools/mega_download.py` (MEGAcmd/megapy/API, resume, manifest),
  `tools/iso_analyzer.py` (PARAM.SFO, EBOOT/PRX/SPU, SHA-256), `tools/recomp_stats.py`
  (гейт полноты PPU/SPU), `tools/test_tools.py`.
- Созданы GitHub Actions: `ci.yml` (тесты инструментов), `recomp.yml` (MEGA→ISO→лифтинг→статистика),
  `build-android.yml` (NDK/APK, за гейтом), `qa.yml` (эмулятор, за гейтом).
- Созданы `config/game.json`, `compat/ice_age3_profiles.json` (шаблон), `docs/TECH_PLAN.md`,
  `docs/ISO_ANALYSIS.md` (шаблон), `docs/MEGA_DOWNLOAD.md`, `.gitignore`, `android/README.md`.

**Какие файлы изменены:** все вышеперечисленные (первый коммит после Initial commit).

**Какие функции реализованы:** загрузчик MEGA, анализатор ISO, статистика рекомпиляции,
CI-скелет. Игровой код, Runtime, Vulkan, аудио, управление, сохранения, лаунчер — НЕ реализованы.

**Какие тесты выполнены:** локальные unit-тесты инструментов (`tools/test_tools.py`) —
см. `TEST_RESULTS.md`. Полная рекомпиляция не запускалась (нет ISO в песочнице).

**Что осталось:** Этап 1 (скачать ISO в Actions, заполнить `docs/ISO_ANALYSIS.md`),
Этап 2 (PPU/SPU-лифтинг + гейт полноты), затем Этапы 3–8.
