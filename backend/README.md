# Alfa Future — бэкенд

ИИ-кабинет предпринимателя для Альфа-Банка: компании и их показатели, совет по стратегии развития,
подбор кредита в чате с ИИ-ассистентом. Модульный монолит на FastAPI; работает в связке с
фронтендом (`../frontend`) и ИИ-ассистентом (`../ai`). Регистрации нет — гостевая сессия.

FastAPI · SQLAlchemy 2 (async) · Alembic · Pydantic v2 · PostgreSQL или SQLite.

## Быстрый старт

Вся связка (сайт + бэкенд + ИИ) — из корня рабочей папки:

```bash
python run-local.py setup
```

```bash
python run-local.py
```

Только бэкенд без Docker (Python 3.13):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m app.cli.db_setup --sqlite
uvicorn app.main:app --reload
```

По умолчанию (`.env.example`) ответы даёт сервис `ai/` на `http://127.0.0.1:8089`; без него —
`ASSISTANT_BACKEND=stub` в `.env`. Только бэкенд в контейнере (заглушка ассистента):
`docker compose up --build`.

Swagger — http://127.0.0.1:8000/docs. Чат и гостевая сессия — под `/assistant`, справочные данные —
под `/api`. Подробно — [docs/RUN.md](docs/RUN.md).

## Документация

Вся документация — в [docs/](docs/README.md):

- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — архитектура, гостевая сессия, путь к микросервисам;
- [API.md](docs/API.md) — ручки для фронтенда;
- [ML_INTEGRATION.md](docs/ML_INTEGRATION.md) — обмен с ИИ-ассистентом;
- [DATABASE.md](docs/DATABASE.md) и [docs/sql](docs/sql) — ER-диаграмма и DDL для Data;
- [STRUCTURE.md](docs/STRUCTURE.md) — структура папок монолита;
- [RUN.md](docs/RUN.md) — запуск бэкенда отдельно и в контейнере.

## Проверки

```bash
ruff check app tests migrations tools
```

```bash
pytest
```
