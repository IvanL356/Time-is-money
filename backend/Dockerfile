# Монолит MVP в одном контейнере: API, миграции и (по желанию) собранный фронтенд на одном порту.
# Сборка и запуск — docs/RUN.md:
#   docker build -t alfa-future .
#   docker run -p 8000:8000 -v alfa-data:/app/data -e SEED_DEMO=true alfa-future
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app
# Собранный фронтенд можно положить в образ (в монорепозитории — его папка dist):
# COPY frontend/dist ./frontend
# или подключить при запуске: -v <папка dist>:/app/frontend:ro

# По умолчанию — SQLite в томе /app/data: контейнер работает без внешней базы.
# PostgreSQL — переопределить CORE_DATABASE_URL и CATALOG_DATABASE_URL при запуске.
ENV ENVIRONMENT=local \
    API_PREFIX=/api \
    CORE_DATABASE_URL=sqlite+aiosqlite:////app/data/alfa_core.db \
    CATALOG_DATABASE_URL=sqlite+aiosqlite:////app/data/alfa_catalog.db \
    FRONTEND_DIST_DIR=/app/frontend \
    ML_EXCHANGE_DIR=/app/ml_exchange \
    SEED_DEMO=false

RUN useradd --create-home --uid 10001 alfa \
    && mkdir -p /app/data /app/ml_exchange /app/frontend \
    && chown alfa /app/data /app/ml_exchange
USER alfa
VOLUME ["/app/data"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

# Сначала базы: создать таблицы (миграции), с SEED_DEMO=true — залить демо-данные; затем сервер
CMD ["sh", "-c", "if [ \"$SEED_DEMO\" = \"true\" ]; then python -m app.cli.db_setup --demo; else python -m app.cli.db_setup; fi && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
