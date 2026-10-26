# Запуск: docker compose и локально

Как поднять бэкенд: весь стенд одной командой через docker compose или без Docker для разработки.

## 1. Docker compose — основной способ

Нужен только Docker (Docker Desktop или Docker Engine с плагином compose). Из папки бэкенда:

```bash
docker compose up --build
```

Поднимаются четыре контейнера:

| Сервис | Что внутри |
|---|---|
| `db` | PostgreSQL 17 с базами `alfa_core` и `alfa_catalog` (том `pgdata`) |
| `api` | бэкенд: при старте применяет миграции, заливает демо-данные и синтетический мир, запускает сервер на порту 8000 |
| `mocks` | моки ЕГРЮЛ/ЕГРИП, «Прозрачного бизнеса» и БКИ на порту 8090 ([MOCKS.md](MOCKS.md)) — тот же образ, другая команда |
| `worker` | воркер конвейера заявок: повторяет запросы к источникам, которые не ответили, и упавшие шаги, закрывает просроченные заявки — тот же образ, команда `python -m app.cli.worker` |

Пятый сервис — `ml` (эталонная сторона ИИ-модели) — только с профилем `ai`, см. раздел 5.

У каждого сервиса — проверка здоровья: у `api` и `mocks` — HTTP, у `db` — `pg_isready`, у `worker` — пульс
(файл, который он обновляет на каждом проходе очереди), поэтому `docker compose up --wait` ждёт готовности
всего стенда. `api` стартует только после того, как `db` прошёл проверку готовности, `worker` — после `api`
(таблицы готовит `api`). От `mocks` при старте никто не зависит: внешний источник может быть
недоступен, и заявки это переживут. Обычные шаги конвейера `api` выполняет сразу после действия
клиента — без воркера заявки тоже доходят до решения, но не повторяют запросы к источникам,
которые не ответили (сценарий 6). Открыть:

- http://127.0.0.1:8000/docs — Swagger; **Authorize**: `username` — email, `password` — пароль;
- http://127.0.0.1:8000/health — процесс жив, http://127.0.0.1:8000/ready — обе базы доступны;
- http://127.0.0.1:8000/api/v1/... — API (все ручки под префиксом с версией);
- http://127.0.0.1:8090/docs — Swagger моков, http://127.0.0.1:8090/_control/faults — настройки сбоев.

Тестовые учётные записи всех ролей и компании сценариев — [TEST_DATA.md](TEST_DATA.md); пароль у всех —
`DEMO_USER_PASSWORD` (по умолчанию — из [app/cli/seed.py](../app/cli/seed.py)). Повторный старт
обновляет демо-данные, а не дублирует их.

**Проверить стенд** — шесть сценариев кейса по HTTP, с решением менеджера, подписью и выдачей,
повторами воркера для S6 и проверкой журнала аудита (около трёх минут; `--wait-s6 0` — без S6):

```bash
docker compose exec api python -m app.cli.smoke
```

**Пройти сценарии руками** — коллекция [Bruno](https://www.usebruno.com/) (открытое ПО, аккаунт
не нужен) в папке [bruno/](../bruno): Open Collection → `bruno`, окружение `local`, папки
по порядку — вход ролей, заявка S1 до выдачи, ручная проверка S4, правила и аудит. Тот же прогон
из консоли: `npx @usebruno/cli run --env local` в папке `bruno`.

Начать с чистых баз:

```bash
docker compose down -v
```

```bash
docker compose up --build
```

Переменные compose (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `API_PORT`, `JWT_SECRET`…) берутся
из окружения или из `.env` рядом с `docker-compose.yml`; без них — значения по умолчанию для
локального стенда. Порт PostgreSQL наружу не публикуется (на машине проверяющего 5432 может быть
занят), подключиться к базе: `docker compose exec db psql -U alfa -d alfa_core`.

**С фронтендом с того же адреса.** Раскомментируйте в `docker-compose.yml` монтирование папки
собранного фронтенда (с `index.html`) в `/app/frontend`. Фронтенд открывается с `/`, его запросы
идут на `/api/v1/...` того же адреса — CORS не нужен. Нет `index.html` — бэкенд пишет
предупреждение в лог и отдаёт только API.

**Отдельный образ с внешним PostgreSQL** — адреса баз и секрет передаются при запуске, в образе
их нет:

```bash
docker build -t alfa-credit-backend .
```

```bash
docker run --rm -p 8000:8000 -e JWT_SECRET=... -e CORE_DATABASE_URL=postgresql+asyncpg://USER:ПАРОЛЬ@ХОСТ:5432/alfa_core -e CATALOG_DATABASE_URL=postgresql+asyncpg://USER:ПАРОЛЬ@ХОСТ:5432/alfa_catalog alfa-credit-backend
```

Сгенерировать секрет: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
Без `SEED_DEMO=true` бэкенд только создаёт недостающие таблицы и не пишет демо-данные.
Строки подключения с паролями не коммитим.

## 2. Локально без Docker (разработка)

Нужен Python 3.13 (`py --list`; поставить — `winget install -e --id Python.Python.3.13`).

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install --require-hashes -r requirements-dev.lock
.\.venv\Scripts\python -m app.cli.db_setup --sqlite
.\.venv\Scripts\python -m uvicorn app.main:app --reload
```

Окружение не нужно активировать — команды вызывают его Python напрямую (активация через
`Activate.ps1` в PowerShell по умолчанию запрещена политикой выполнения скриптов). На Linux
и macOS — `python3.13 -m venv .venv` и `.venv/bin/python -m …`.

- `--sqlite` включает в `.env` локальные файлы `data/alfa_core.db` и `data/alfa_catalog.db`
  и заливает демо-данные. Создаёт `.env` из `.env.example`, если его нет (с новым `JWT_SECRET`).
- С PostgreSQL: вписать адреса в `CORE_DATABASE_URL` и `CATALOG_DATABASE_URL` в `.env`
  и запустить `python -m app.cli.db_setup --demo` — базы создадутся сами. Можно взять базу из
  compose, открыв её порт (закомментированный блок `ports` у `db`).
- Команду `db_setup` можно запускать повторно: она догоняет миграции и не трогает данные.
- Моки внешних источников локально: `python -m uvicorn mocks.main:app --port 8090`.
- Воркер конвейера локально: `python -m app.cli.worker` (один проход — `--once`, жив ли — `--check`).
- Проверить локальный стенд: `python -m app.cli.smoke` (нужны API, моки и воркер).

## 3. Зависимости

| Файл | Что в нём | Кто использует |
|---|---|---|
| `requirements.txt` | прямые зависимости бэкенда с точными версиями — правится руками | вход для lock-файла |
| `requirements-dev.txt` | + pytest, pytest-asyncio, ruff | вход для dev-lock |
| `requirements.lock` | все зависимости с транзитивными, точные версии и хеши | Docker-образ |
| `requirements-dev.lock` | то же + инструменты разработки | CI и локальная разработка |

Lock-файлы универсальные: подходят для любой ОС и архитектуры с Python 3.13; pip проверяет хеш
каждого пакета (`--require-hashes`). Версия Python закреплена в Dockerfile (тег и дайджест образа)
и в CI. После правки `requirements*.txt` lock-файлы пересобираются через
[uv](https://github.com/astral-sh/uv) — он нужен только разработчику и в проект не входит:

```bash
uv pip compile requirements.txt --universal --python-version 3.13 --generate-hashes --no-header -o requirements.lock
```

```bash
uv pip compile requirements-dev.txt --universal --python-version 3.13 --generate-hashes --no-header -o requirements-dev.lock
```

Заголовок-комментарий в начале lock-файлов после пересборки нужно вернуть.

## 4. Переменные окружения

| Переменная | По умолчанию | Что задаёт |
|---|---|---|
| `JWT_SECRET` | — | секрет подписи токенов. **Задать обязательно**; при `ENVIRONMENT=staging/production` со значением-заглушкой сервер не стартует |
| `ENVIRONMENT` | `local` | `production` прячет Swagger и оставляет CORS только из списка |
| `CORE_DATABASE_URL` | — (в compose — база `db`) | БД core (старое имя `USERS_DATABASE_URL` тоже принимается) |
| `CATALOG_DATABASE_URL` | — (в compose — база `db`) | БД каталога (старое имя `CREDITS_DATABASE_URL` тоже принимается) |
| `API_PREFIX` | `/api/v1` | префикс всех ручек API |
| `FRONTEND_DIST_DIR` | `/app/frontend` в образе | папка собранного фронтенда; пусто — только API |
| `SEED_DEMO` | `false` в образе, `true` в compose | `true` — при старте залить демо-данные |
| `DEMO_USER_EMAIL`, `DEMO_USER_PASSWORD` | из `app/cli/seed.py` | вход демо-пользователя |
| `CORS_ORIGINS` | `localhost:5173`, `127.0.0.1:5173`, `127.0.0.1:8080` | адреса фронтенда, если он на другом адресе |
| `ASSISTANT_BACKEND` | `stub` | `ml` — отвечает модель ML |
| `SCORER_BACKEND` | `rule_based` | `ml` — шансы одобрения считает модель |
| `ML_TRANSPORT` | `file` | `file` — папка обмена, `http` — HTTP-сервис модели |
| `ML_EXCHANGE_DIR` | `/app/ml_exchange` в образе | папка обмена с моделью |
| `ML_EXCHANGE_MOUNT` | том `ml-exchange` | только compose: что подключить в `/app/ml_exchange` — том или папку (`./ml_exchange`) |
| `ML_HTTP_URL` | — | адрес HTTP-сервиса модели |
| `ML_TIMEOUT_SECONDS` | `120` | сколько ждать ответа модели |
| `EXPLAINER_BACKEND`, `EXPLAIN_TIMEOUT_SECONDS` | `template`, `20` | `ml` — пересказ решения пишет модель; сколько её ждать, потом — шаблон |
| `ML_MAX_DATA_ROUNDS` | `2` | сколько раз модель может попросить у бэкенда данные (`need_data`) в одном запросе |
| `EXTERNAL_SOURCES_URL` | `http://127.0.0.1:8090`, в compose — `http://mocks:8090` | адрес внешних источников (моков) |
| `EXTERNAL_TIMEOUT_SECONDS`, `EXTERNAL_RETRIES` | `3`, `2` | таймаут одной попытки и число повторов при сбое источника |
| `EXTERNAL_RETRY_BACKOFF_SECONDS`, `EXTERNAL_RETRY_MAX_WAIT_SECONDS` | `0.3`, `2` | пауза перед первым повтором (дальше — вдвое больше) и её предел |
| `DRAFT_TTL_DAYS`, `NEEDS_INFO_TTL_DAYS`, `SIGN_TTL_DAYS` | `30`, `14`, `10` | срок черновика, ответа на уточнения банка и подписания документов; срок предложения — в кредитной политике (`offer_valid_days`) |
| `EXPIRE_EVERY_SECONDS` | `60` | как часто воркер закрывает заявки с прошедшим сроком |
| `PIPELINE_INLINE` | `true` | шаги конвейера сразу после действия клиента, в процессе API; `false` — всё выполняет воркер |
| `ENRICHMENT_RETRY_DELAYS_SECONDS` | `[10,30,60]` | паузы перед повторными запросами к источникам, которые не ответили; после последней — менеджер |
| `JOB_MAX_ATTEMPTS`, `WORKER_POLL_SECONDS` | `20`, `2` | после стольких сбоев шага задача — `failed`; как часто воркер смотрит очередь |
| `WORKER_HEARTBEAT_FILE`, `WORKER_HEARTBEAT_MAX_AGE_SECONDS` | файл во временной папке, `120` | пульс воркера: обновляется на каждом проходе очереди; старше — `python -m app.cli.worker --check` и healthcheck в compose считают воркер зависшим |
| `LOG_FORMAT`, `LOG_LEVEL` | `json`, `INFO` | `json` — строка JSON на событие с `request_id`; `text` — для чтения глазами |
| `RATE_LIMIT_ENABLED` | `true` | лимит частоты запросов (`429 rate_limited`) |
| `RATE_LIMIT_AUTH_PER_MINUTE`, `RATE_LIMIT_WRITE_PER_MINUTE`, `RATE_LIMIT_READ_PER_MINUTE` | `10`, `60`, `600` | вход и регистрация с одного адреса; изменения и чтение на пользователя |
| `IDEMPOTENCY_TTL_HOURS` | `24` | сколько хранится ответ на запрос с `Idempotency-Key` |
| `RULES_DIR`, `SCORING_RULESET`, `CREDIT_POLICY` | `config/rules`, `scoring-v1`, `credit-policy-v1` | папка и имена файлов правил скоринга и кредитной политики (без `.toml`) |
| `SYNTHETIC_SEED`, `SYNTHETIC_CLIENTS`, `SYNTHETIC_PROSPECTS` | `20261020`, `20`, `10` | синтетический мир — одинаковые у API и моков ([TEST_DATA.md](TEST_DATA.md)) |
| `MOCK_LATENCY_MS`, `MOCK_JITTER_MS` | `150`, `100` | задержка ответов моков |
| `MOCK_ERROR_RATE`, `MOCK_TIMEOUT_RATE` | `0`, `0` | доля ответов `503` и ответов дольше таймаута ([MOCKS.md](MOCKS.md)) |
| `MOCK_TIMEOUT_DELAY_MS`, `MOCK_CONTROL_TOKEN` | `10000`, пусто | длительность «таймаута»; токен служебных ручек моков |
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | `alfa`, `alfa-local-only` | только compose: учётная запись PostgreSQL |
| `API_PORT`, `MOCKS_PORT` | `8000`, `8090` | только compose: порты API и моков на машине |

**Логи и остановка.** API и воркер пишут в stdout JSON-строки (`docker compose logs api`);
у каждой — `request_id`, тот же, что в заголовке ответа `X-Request-ID` и в журнале аудита.
По `SIGTERM` (`docker compose stop`) uvicorn до 20 с доделывает начатые запросы, воркер доделывает
начатую задачу и новых не берёт; compose ждёт до 30 с. Если процесс всё же убит посреди шага,
задача вернётся в очередь по истечении аренды.

## 5. Подключить ИИ-модель

ИИ по умолчанию выключен: всё работает без модели. Включается переменными
`ASSISTANT_BACKEND=ml`, `SCORER_BACKEND=ml`, `EXPLAINER_BACKEND=ml` (по отдельности). Модель
не ответила — бэкенд отвечает без неё, ошибки пользователю нет.

- **В docker compose** — профиль `ai`: рядом с API поднимается сервис `ml`, эталонная сторона
  модели ([tools/ml_file_worker_example.py](../tools/ml_file_worker_example.py)) по файловому
  обмену, без GPU и без весов:

```bash
ASSISTANT_BACKEND=ml EXPLAINER_BACKEND=ml docker compose --profile ai up --build
```

  С `OLLAMA_URL` (например, `http://host.docker.internal:11434`) пересказ решения и ответы чата
  пишет локальная модель с открытыми весами через Ollama (`OLLAMA_MODEL`).
- **Модель на этой машине вне Docker** (бэкенд — в compose): папка обмена по умолчанию — том
  Docker; чтобы модель её видела, подключите папку рядом с `docker-compose.yml` —
  `ML_EXCHANGE_MOUNT=./ml_exchange docker compose up` (на Linux — `chmod 777 ml_exchange`) и
  запустите `python tools/ml_file_worker_example.py --exchange-dir ml_exchange`.
- **Бэкенд без Docker**: модель читает `ml_exchange/requests/*.json` и пишет
  `ml_exchange/responses/*.json` в папке проекта.
- **По HTTP**: `ML_TRANSPORT=http`, `ML_HTTP_URL=http://<адрес модели>`.

Формат, задачи `chat`, `score`, `explain` и протокол `need_data` — [ML_INTEGRATION.md](ML_INTEGRATION.md).

## 6. Проверки перед коммитом

```bash
ruff check app tests migrations tools synthetic mocks
```

```bash
ruff format --check app tests migrations tools synthetic mocks
```

```bash
pytest
```

Поменяли ручку — обновите схему для фронтенда (`python -m app.cli.openapi --write`), поменяли
машину состояний — диаграмму (`python -m app.cli.state_diagram --write`), зависимости — список
лицензий (`python tools/third_party_notices.py --write`). Тесты напомнят про первые два.

Тесты работают на своих SQLite-файлах и не зависят от `.env`. Те же проверки и сборку образа
запускает CI (`.github/workflows/backend-tests.yml`) — в монорепозитории укажите в нём папку
бэкенда (`working-directory`).

## 7. Общий образ монорепозитория (пример)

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

# 2. Бэкенд + собранный фронтенд в одном образе (база — PostgreSQL, адреса задаются при запуске)
FROM python:3.13.16-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.lock .
RUN pip install --require-hashes -r requirements.lock
COPY backend/alembic.ini .
COPY backend/migrations ./migrations
COPY backend/app ./app
COPY --from=frontend /src/dist ./frontend
ENV ENVIRONMENT=local FRONTEND_DIST_DIR=/app/frontend
RUN useradd --create-home --uid 10001 alfa
USER alfa
EXPOSE 8000
CMD ["sh", "-c", "python -m app.cli.db_setup && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

Фронтенду в таком образе задать адрес API `/api/v1` (в `VITE_API_URL` или аналоге).

## 8. Частые проблемы

| Что видно | Причина | Что сделать |
|---|---|---|
| `RuntimeError: Задайте JWT_SECRET` | сервер в режиме staging/production со стандартным секретом | передать `-e JWT_SECRET=...` |
| `В .env не хватает или неверно заданы: CORE_DATABASE_URL…` | контейнер запущен без адресов баз | запускать через `docker compose up` или передать `-e CORE_DATABASE_URL=… -e CATALOG_DATABASE_URL=…` |
| `БД core: не применены миграции` в логе | базы не подготовлены | `python -m app.cli.db_setup` (в контейнере выполняется при старте) |
| `В таблице credit_products нет колонок…` | таблица каталога отличается от ожидаемой | сверить с [sql/catalog_schema.sql](sql/catalog_schema.sql) |
| `Bind for 0.0.0.0:8000 failed: port is already allocated` | порт 8000 занят | `API_PORT=8001 docker compose up` |
| `/` открывает Swagger, а не кабинет | фронтенд не подключён | смонтировать папку с `index.html` в `/app/frontend` |
| `Activate.ps1 … running scripts is disabled` | политика PowerShell запрещает скрипты | не активировать окружение: `.\.venv\Scripts\python -m …` (раздел 2) |
| `ML_TRANSPORT=file`: ответы по шаблону, в логе `папка обмена … недоступна` | у пользователя приложения нет права записи в папку обмена (на Linux — папка, созданная Docker от root) | использовать том по умолчанию (без `ML_EXCHANGE_MOUNT`) или `chmod 777 ml_exchange` |
| `Bind for 0.0.0.0:8090 failed` | порт моков занят | `MOCKS_PORT=8091 docker compose up` |
| `ConnectionRefusedError` / `не отвечает` | PostgreSQL недоступен | проверить адрес в `*_DATABASE_URL`; локально без PostgreSQL — `python -m app.cli.db_setup --sqlite` |
| `WinError 10013` при `uvicorn` локально | порт 8000 занят другим процессом | остановить его или `python -m uvicorn app.main:app --port 8001` |
