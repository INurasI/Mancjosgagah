# Уведомления о сторонних проектах

На текущем этапе сторонние репозитории **не скопированы в рабочее дерево проекта**.
Workflow временно checkout'ит закреплённые ревизии инструментов, удаляет временные
файлы вместе с runner; это не включает игровой код в публичные артефакты.

## ps3recomp

- Репозиторий: <https://github.com/sp00nznet/ps3recomp>
- Используемая ревизия workflow: `e85647a33ce5f9391788f0e3f52ab395a7fe6a89`
- Лицензия: MIT
- Copyright: Ned Heller / sp00nznet (согласно LICENSE закреплённой ревизии).
- Применение: PPU/SPU tooling; Android-интеграция не начата.

## demons-souls-recomp (только SELF-tools)

- Репозиторий: <https://github.com/timboat/demons-souls-recomp>
- Используемая ревизия workflow: `50e2e9afcb0e0219146a7e19fd2d0c149b75bd45`
- Лицензия: MIT, Copyright (c) timboat (см. LICENSE указанной ревизии).
- Используемые внешние утилиты: `tools/fetch_keys.py`, `tools/decrypt_self.py`.
  SELF-ключи создаются только во временной среде Actions и не сохраняются.
- В `decrypt_self.py` сохранено указание источника/авторства реализации из
  `sp00nznet/twistedmetal` (MIT; Ned Heller / sp00nznet); при дальнейшем копировании
  файлов соответствующее уведомление и текст лицензии должны быть сохранены.

## Resistance2Port

- Репозиторий: <https://github.com/miroslavdanutalexandru-alt/Resistance2Port>
- Рассматривался только в аудите (`docs/AUDIT.md`); его RPCS3-renderer-патч GPL-2.0
  в этот проект не переносится и не используется как графическая основа.
