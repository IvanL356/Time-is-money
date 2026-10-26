# Образ бэкенда: API, миграции и (по желанию) собранный фронтенд на одном порту.
# Обычный запуск — вместе с PostgreSQL через docker compose (docker-compose.yml, docs/RUN.md).
# Базовый образ закреплён тегом и дайджестом: сборка воспроизводима на любой машине и архитектуре.
FROM python:3.13.16-slim-trixie@sha256:70729b46c69b4f1e97c4822c1af3df53a1476cf5ddc6c087c0c10bc3a5678c2f

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Только lock-файл: точные версии всех зависимостей, pip сверяет хеш каждого пакета
COPY requirements.lock .
RUN pip install --require-hashes -r requirements.lock && pip check

COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app
# Правила скоринга и кредитной политики: версия и хеш файла пишутся в каждое решение
COPY config ./config
# Синтетический мир (демо-данные) и мок-сервисы внешних источников: тот же образ запускается
# сервисом mocks другой командой. В продакшен-сборке банка эти две папки не нужны
COPY synthetic ./synthetic
COPY mocks ./mocks
# Собранный фронтенд можно положить в образ (в монорепозитории — его папка dist):
# COPY frontend/dist ./frontend
# или подключить при запуске: -v <папка dist>:/app/frontend:ro

# Адреса баз (CORE_DATABASE_URL, CATALOG_DATABASE_URL) и JWT_SECRET задаются при запуске —
# в образе их нет. Без них подготовка баз остановится с понятной ошибкой.
ENV ENVIRONMENT=local \
    FRONTEND_DIST_DIR=/app/frontend \
    ML_EXCHANGE_DIR=/app/ml_exchange \
    SEED_DEMO=false

RUN useradd --create-home --uid 10001 alfa \
    && mkdir -p /app/ml_exchange /app/frontend \
    && chown alfa /app/ml_exchange
USER alfa

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

# Сначала базы: создать таблицы (миграции), с SEED_DEMO=true — залить демо-данные; затем сервер.
# exec — uvicorn получает SIGTERM сам и до 20 с доделывает начатые запросы; журнал запросов
# пишет приложение (JSON, с request_id), поэтому access-лог uvicorn выключен
CMD ["sh", "-c", "if [ \"$SEED_DEMO\" = \"true\" ]; then python -m app.cli.db_setup --demo; else python -m app.cli.db_setup; fi && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log --timeout-graceful-shutdown 20"]
