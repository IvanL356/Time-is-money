# Документация бэкенда

Кредитный конвейер для малого бизнеса: от потребности до выдачи кредита. Запуск и сценарий
проверки — в [README](../README.md) в корне.

## Проверяющим

1. [README](../README.md) — что это, запуск одной командой, шесть сценариев и что в каждом увидеть.
   [SCENARIOS.md](SCENARIOS.md) — два сценария пользователя (не определился со стратегией / уже
   выбрал) по шагам: кто что делает, экраны, ручки, альтернативы, бизнес-правила.
2. [TEST_DATA.md](TEST_DATA.md) — тестовые учётные записи по ролям и компании сценариев.
3. [process.md](process.md) — исследование и модель процесса: участники, этапы, данные, проверки,
   модель решения, роли, границы MVP, связь «потребность → сценарий → функция».
4. [STATE_MACHINE.md](STATE_MACHINE.md) — статусы заявки, переходы и тексты для клиента.
5. [assumptions.md](assumptions.md) — что смоделировано и почему; [roadmap.md](roadmap.md) —
   ограничения и развитие.

## По ролям

| Кому | Документ |
|---|---|
| фронтенду | [API.md](API.md) — ручки, форматы, ошибки, раздел «экран → ручки»; [openapi.json](openapi.json) — схема; коллекция [Bruno](../bruno) |
| ML-команде | [ML_INTEGRATION.md](ML_INTEGRATION.md) — задачи `chat`, `score`, `explain`, протокол `need_data`, запасные ответы, профиль `ai` |
| Data-инженеру | [DATABASE.md](DATABASE.md) — ER-диаграмма, решения по схеме, индексы, аналитические запросы; DDL — [sql/core_schema.sql](sql/core_schema.sql), [sql/catalog_schema.sql](sql/catalog_schema.sql) |
| разработчикам | [ARCHITECTURE.md](ARCHITECTURE.md) — компоненты, модули, путь заявки, сквозное, масштабирование; [STRUCTURE.md](STRUCTURE.md) — папки и правила зависимостей |
| тем, кто запускает | [RUN.md](RUN.md) — docker compose, без Docker, переменные, ИИ-модель, частые проблемы |
| всем, кто тестирует сбои | [MOCKS.md](MOCKS.md) — контракты моков ЕГРЮЛ/ЕГРИП, ФНС и БКИ, управление задержками и ошибками |

## Как документация поддерживается актуальной

- Таблицы и диаграмма статусов в [STATE_MACHINE.md](STATE_MACHINE.md) строятся из кода
  (`python -m app.cli.state_diagram --write`), схема [openapi.json](openapi.json) — тоже
  (`python -m app.cli.openapi --write`); тесты падают, если документ отстал.
- Таблицы компаний и учётных записей в [TEST_DATA.md](TEST_DATA.md) строит генератор синтетики
  (`python -m synthetic docs --write`).
- Коллекция Bruno сверяется с OpenAPI тестом `tests/test_bruno.py`, DDL — с миграциями
  ([DATABASE.md](DATABASE.md), раздел 9).
