# Запуск: локально и в контейнере

Как поднять бэкенд монолитного MVP: в один контейнер или без Docker для разработки.
Актуально на 21 октября 2026. Всю связку — сайт, бэкенд и ИИ-ассистент — поднимает
`python run-local.py` или `docker compose up --build` в корне рабочей папки (см. `../README.md` рядом
с папками `ai/` и `frontend/`); здесь — бэкенд отдельно.

## 1. Один контейнер (Docker)

Образ содержит API и миграции. При старте контейнер готовит базы
(`python -m app.cli.db_setup`) и запускает сервер на порту 8000. По умолчанию базы — SQLite-файлы
в томе `/app/data`: внешняя база не нужна.

**Сборка** (из папки `backendRFM`):

```bash
docker build -t alfa-future-backend .
```

**Запуск с демо-данными** (три компании фронтенда `cafe`/`build`/`shop` и каталог из 6 продуктов):

```bash
docker run --rm -p 8000:8000 -v alfa-data:/app/data -e SEED_DEMO=true alfa-future-backend
```

Открыть:

- http://127.0.0.1:8000/docs — Swagger; для ручек `/assistant/chats` выполните
  `POST /assistant/guest-session` и вставьте `access_token` в **Authorize**;
- http://127.0.0.1:8000/health, http://127.0.0.1:8000/ready — проверка процесса и обеих баз;
- http://127.0.0.1:8000/ — фронтенд, если он подключён (ниже).

Регистрации нет: фронтенд работает в гостевой сессии. Данные живут в томе `alfa-data` и
переживают перезапуск.
Повторный старт с `SEED_DEMO=true` обновляет демо-данные, а не дублирует их.

**То же через docker compose** — с демо-данными и встроенной заглушкой ассистента (без `ai/`):

```bash
docker compose up --build
```

**С PostgreSQL** в соседнем контейнере (ближе к общему стенду; базы `alfa_core` и `alfa_catalog`
создаются сами):

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up --build
```

**С внешним PostgreSQL** (сервер Data) — передать адреса баз:

```bash
docker run --rm -p 8000:8000 -e CORE_DATABASE_URL=postgresql+asyncpg://alfa_backend:ПАРОЛЬ@ХОСТ:5432/alfa_core -e CATALOG_DATABASE_URL=postgresql+asyncpg://alfa_backend:ПАРОЛЬ@ХОСТ:5432/alfa_catalog alfa-future-backend
```

Без `SEED_DEMO` бэкенд только создаёт недостающие таблицы и ничего не пишет в каталог и
показатели — их ведёт Data ([DATABASE.md](DATABASE.md)). Строки подключения с паролями
не коммитим и не пишем в общие чаты.

**С фронтендом с того же адреса.** Положите собранный фронтенд (папку с `index.html`) в образ
или подключите при запуске:

```bash
docker run --rm -p 8000:8000 -v alfa-data:/app/data -v /путь/к/frontend/dist:/app/frontend:ro alfa-future-backend
```

Фронтенд открывается с `/`, его запросы идут на `/assistant/*` и `/api/...` того же адреса — CORS
не нужен. Адреса страниц SPA (`/cabinet/products`, `/assistant`) отдают `index.html`. Нет
`index.html` — бэкенд пишет предупреждение в лог и отдаёт только API.


## 2. Локально без Docker (разработка)

Нужен Python 3.13 (подойдут 3.12–3.14; `py --list`, поставить —
`winget install -e --id Python.Python.3.13`).

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m app.cli.db_setup --sqlite
uvicorn app.main:app --reload
```

- `--sqlite` включает в `.env` локальные файлы `data/alfa_core.db` и `data/alfa_catalog.db`
  и заливает демо-данные. Создаёт `.env` из `.env.example`, если его нет.
- С локальным PostgreSQL: вписать пароль в `CORE_DATABASE_URL` и `CATALOG_DATABASE_URL` в `.env`
  и запустить `python -m app.cli.db_setup --demo` — базы создадутся сами.
- Команду `db_setup` можно запускать повторно: она догоняет миграции и не трогает данные.

## 3. Переменные окружения

| Переменная | В образе по умолчанию | Что задаёт |
|---|---|---|
| `ENVIRONMENT` | `local` | `production` прячет Swagger и оставляет CORS только из списка |
| `CORE_DATABASE_URL` | SQLite `/app/data/alfa_core.db` | БД core (старое имя `USERS_DATABASE_URL` тоже принимается) |
| `CATALOG_DATABASE_URL` | SQLite `/app/data/alfa_catalog.db` | БД каталога (старое имя `CREDITS_DATABASE_URL` тоже принимается) |
| `API_PREFIX` | `/api` | префикс справочных ручек: компании, каталог, подбор |
| `ASSISTANT_PREFIX` | `/assistant` | префикс гостевой сессии и чата — как во фронтенде |
| `GUEST_SESSION_TTL_HOURS` | `24` | сколько живёт гостевая сессия |
| `FRONTEND_DIST_DIR` | `/app/frontend` | папка собранного фронтенда; пусто — только API |
| `SEED_DEMO` | `false` | `true` — при старте залить демо-данные (только для своей базы) |
| `CORS_ORIGINS` | `localhost:5173`, `127.0.0.1:5173`, `127.0.0.1:8080` | адреса фронтенда, если он на другом адресе |
| `ASSISTANT_BACKEND` | `stub` | `ml` — отвечает ИИ-ассистент (`ai/`); в `.env.example` — `ml` |
| `SCORER_BACKEND` | `rule_based` | `ml` — шансы одобрения считает модель |
| `ML_TRANSPORT` | `file` | `http` — HTTP-сервис модели (связка с `ai/`), `file` — папка обмена |
| `ML_EXCHANGE_DIR` | `/app/ml_exchange` | папка обмена с моделью |
| `ML_HTTP_URL` | — | адрес HTTP-сервиса модели: `http://127.0.0.1:8089` локально, `http://ai:8089` в Docker |
| `ML_TIMEOUT_SECONDS` | `120` | сколько ждать ответа модели |
| `SENTRY_DSN` | — | отправка ошибок в Sentry (только staging/production) |

## 4. Подключить ИИ-модель

- **Через папку**: модель читает `ml_exchange/requests/*.json` и пишет `ml_exchange/responses/*.json`.
  В compose папка проброшена в контейнер; модель запускается рядом:
  `python tools/ml_file_worker_example.py --exchange-dir ml_exchange` (эталонная заглушка).
- **По HTTP** (основной путь): `ML_TRANSPORT=http`, `ML_HTTP_URL=http://127.0.0.1:8089` — сервис `ai/`
  (`python run-local.py` в корне поднимает его вместе с бэкендом).

Включается переменной `ASSISTANT_BACKEND=ml`; скоринг оставить `SCORER_BACKEND=rule_based` — модели
вероятности одобрения у `ai/` нет. Формат — [ML_INTEGRATION.md](ML_INTEGRATION.md).

## 5. Проверки перед коммитом

```bash
ruff check app tests migrations tools
```

```bash
ruff format --check app tests migrations tools
```

```bash
pytest
```

Тесты работают на своих SQLite-файлах и не зависят от `.env`. Те же проверки запускает CI
(`.github/workflows/backend-tests.yml`) — в монорепозитории укажите в нём папку бэкенда
(`working-directory`).

## 6. Общий образ монорепозитория (пример)

Когда фронтенд, бэкенд и ML лягут в один каталог ([STRUCTURE.md](STRUCTURE.md), раздел 7),
единый образ собирает фронтенд и кладёт его рядом с бэкендом. Пример — не проверялся, команды
сборки фронтенда уточнить у фронтенда:

```dockerfile
# 1. Сборка фронтенда
FROM node:22-alpine AS frontend
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2. Бэкенд + собранный фронтенд в одном образе
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY backend/alembic.ini .
COPY backend/migrations ./migrations
COPY backend/app ./app
COPY --from=frontend /src/dist ./frontend
ENV ENVIRONMENT=local API_PREFIX=/api FRONTEND_DIST_DIR=/app/frontend \
    CORE_DATABASE_URL=sqlite+aiosqlite:////app/data/alfa_core.db \
    CATALOG_DATABASE_URL=sqlite+aiosqlite:////app/data/alfa_catalog.db
RUN useradd --create-home --uid 10001 alfa && mkdir -p /app/data && chown alfa /app/data
USER alfa
VOLUME ["/app/data"]
EXPOSE 8000
CMD ["sh", "-c", "python -m app.cli.db_setup && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

Фронтенду в таком образе задать адрес API `/api` (в `VITE_API_URL` или аналоге).

## 7. Частые проблемы

| Что видно | Причина | Что сделать |
|---|---|---|
| `БД core: не применены миграции` в логе | базы не подготовлены | `python -m app.cli.db_setup` (в контейнере выполняется при старте) |
| `В таблице credit_products нет колонок…` | таблица каталога у Data отличается от ожидаемой | сверить с [sql/catalog_schema.sql](sql/catalog_schema.sql) |
| в базе core рядом с новыми таблицами лежат `app_user`, `company`, `chat`… | для core взяли базу прошлой версии | бэкенд старые таблицы не использует; лучше новая пустая база ([DATABASE.md](DATABASE.md), раздел 7) |
| `502 ml_unavailable` в чате | сервис `ai/` не запущен или недоступен по `ML_HTTP_URL` | запустить его (`python run-local.py` в корне) или временно `ASSISTANT_BACKEND=stub` |
| `401 invalid_guest_session` | гостевая сессия истекла или база пересоздана | фронтенд сам заводит новую; в Swagger — новый `POST /assistant/guest-session` |
| `/` отвечает 404 | фронтенд не подключён | смонтировать папку с `index.html` в `/app/frontend` |
| `ConnectionRefusedError` / `не отвечает` | PostgreSQL недоступен | проверить адрес в `*_DATABASE_URL`; без PostgreSQL — SQLite по умолчанию |
| `WinError 10013` при `uvicorn` локально | порт 8000 занят другим процессом | остановить его или `uvicorn app.main:app --port 8001` |
