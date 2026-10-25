"""Точка сборки монолита: модули подключаются здесь и только здесь.

Запуск: uvicorn app.main:app  (в контейнере — см. docs/RUN.md)
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import sentry_sdk
from fastapi import APIRouter, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from app.core.config import LOCAL_ORIGIN_REGEX, app_configs, settings
from app.core.database import catalog_engine, core_engine
from app.core.error_handlers import register_exception_handlers
from app.core.migrations import schema_problem
from app.modules.catalog.api.router import router as catalog_router
from app.modules.companies.api.router import router as companies_router
from app.modules.consultations.api.router import router as consultations_router
from app.modules.guests.api.router import router as guests_router
from app.modules.recommendations.api.router import router as recommendations_router

logger = logging.getLogger(__name__)

# Модули монолита. Вынести модуль в сервис = убрать его роутер отсюда и поднять отдельно.
# Справочные данные — под /api; чат с ассистентом — под /assistant, как ждёт фронтенд
API_ROUTERS = (companies_router, catalog_router, recommendations_router)
ASSISTANT_ROUTERS = (guests_router, consultations_router)
ENGINES = {"core": core_engine, "catalog": catalog_engine}

if settings.SENTRY_DSN and settings.ENVIRONMENT.is_deployed:
    sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Сервер стартует и без БД (Swagger доступен), но сразу говорит, что не так и как починить
    for section, engine in ENGINES.items():
        if problem := await schema_problem(engine, section):
            logger.warning("БД %s: %s. Подготовить базы: python -m app.cli.db_setup", section, problem)
    yield
    for engine in ENGINES.values():
        await engine.dispose()


async def health() -> dict[str, str]:
    """Liveness: процесс жив."""
    return {"status": "ok", "version": settings.APP_VERSION}


async def _ping(engine: AsyncEngine) -> bool:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


async def ready() -> JSONResponse:
    """Readiness: обе базы доступны. 503, если хотя бы одна недоступна."""
    checks = {f"{section}_db": await _ping(engine) for section, engine in ENGINES.items()}
    is_ready = all(checks.values())
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ok" if is_ready else "unavailable", "checks": checks},
    )


class SpaStaticFiles(StaticFiles):
    """Файлы сборки отдаются как есть, а адрес страницы SPA (/cabinet/products, /assistant) — index.html:
    маршруты решает роутер фронтенда. Несуществующий файл с расширением (/app.js) — честный 404."""

    async def get_response(self, path: str, scope: Scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != status.HTTP_404_NOT_FOUND or Path(path).suffix:
                raise
            return await super().get_response("index.html", scope)


def mount_frontend(app: FastAPI) -> None:
    """Собранный фронтенд с корня сайта — монолит в одном контейнере. Подключается последним,
    поэтому /api, /assistant/*, /docs, /health и /ready он не перекрывает."""
    if not settings.FRONTEND_DIST_DIR:
        return
    directory = Path(settings.FRONTEND_DIST_DIR)
    if not (directory / "index.html").is_file():
        logger.warning("FRONTEND_DIST_DIR=%s: нет index.html — фронтенд не подключён", directory)
        return
    app.mount("/", SpaStaticFiles(directory=directory, html=True), name="frontend")


def create_app() -> FastAPI:
    app = FastAPI(**app_configs, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_origin_regex=LOCAL_ORIGIN_REGEX if settings.ENVIRONMENT.is_local else None,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=settings.CORS_HEADERS,
        expose_headers=["Retry-After"],
    )
    register_exception_handlers(app)

    for prefix, routers in (
        (settings.API_PREFIX, API_ROUTERS),
        (settings.ASSISTANT_PREFIX, ASSISTANT_ROUTERS),
    ):
        group = APIRouter(prefix=prefix)
        for router in routers:
            group.include_router(router)
        app.include_router(group)

    app.add_api_route("/health", health, methods=["GET"], tags=["Служебное"])
    app.add_api_route("/ready", ready, methods=["GET"], tags=["Служебное"])
    mount_frontend(app)
    return app


app = create_app()
