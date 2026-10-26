"""Точка сборки монолита: модули подключаются здесь и только здесь.

Запуск: uvicorn app.main:app  (в контейнере — см. docs/RUN.md)
"""

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import LOCAL_ORIGIN_REGEX, app_configs, settings
from app.core.database import catalog_engine, core_engine
from app.core.error_handlers import register_exception_handlers
from app.core.idempotency import IdempotencyMiddleware
from app.core.logging import configure_logging
from app.core.middleware import LegacyPathMiddleware, RequestContextMiddleware
from app.core.migrations import schema_problem
from app.core.rate_limit import RateLimitMiddleware, rate_limit_settings
from app.modules.applications.api.bank_router import router as bank_router
from app.modules.applications.api.router import router as applications_router
from app.modules.audit.api.router import router as audit_router
from app.modules.catalog.api.router import router as catalog_router
from app.modules.companies.api.router import router as companies_router
from app.modules.consultations.api.router import assistant_router
from app.modules.consultations.api.router import router as consultations_router
from app.modules.identity.api.router import router as identity_router
from app.modules.identity.application.services import user_id_from_authorization
from app.modules.identity.infrastructure.config import INSECURE_SECRETS, auth_settings
from app.modules.notifications.api.router import router as notifications_router
from app.modules.recommendations.api.router import calculator_router
from app.modules.recommendations.api.router import router as recommendations_router

logger = logging.getLogger(__name__)

# Модули монолита. Вынести модуль в сервис = убрать его роутер отсюда и поднять отдельно
MODULE_ROUTERS = (
    identity_router,
    companies_router,
    catalog_router,
    recommendations_router,
    calculator_router,
    applications_router,
    bank_router,
    audit_router,
    notifications_router,
    consultations_router,
    assistant_router,  # старые адреса ассистента для фронтенда (вне схемы API)
)
ENGINES = {"core": core_engine, "catalog": catalog_engine}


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


def mount_frontend(app: FastAPI) -> None:
    """Собранный фронтенд с корня сайта — монолит в одном контейнере. Подключается последним,
    поэтому /api, /docs, /health и /ready он не перекрывает. Фронтенда нет — корень ведёт
    в Swagger, чтобы адрес из README сразу показывал API."""
    directory = Path(settings.FRONTEND_DIST_DIR) if settings.FRONTEND_DIST_DIR else None
    if directory and (directory / "index.html").is_file():
        app.mount("/", StaticFiles(directory=directory, html=True), name="frontend")
        return
    if directory:
        logger.info(
            "Фронтенд не подключён: в FRONTEND_DIST_DIR=%s нет index.html — бэкенд отдаёт только API",
            directory,
        )
    if app.docs_url:
        app.add_api_route("/", lambda: RedirectResponse(app.docs_url), include_in_schema=False)


def create_app() -> FastAPI:
    # С секретом-заглушкой любой может подписать себе токен — на сервере такое не запускаем
    if settings.ENVIRONMENT.is_deployed and auth_settings.JWT_SECRET in INSECURE_SECRETS:
        raise RuntimeError("Задайте JWT_SECRET: со стандартным значением сервер не запускается")
    if settings.ENVIRONMENT.is_deployed and auth_settings.DEMO_OPEN_ACCESS:
        raise RuntimeError("DEMO_OPEN_ACCESS — только для локального стенда: на сервере выключите его")

    configure_logging()
    if auth_settings.DEMO_OPEN_ACCESS:
        logger.warning("DEMO_OPEN_ACCESS: запросы без токена выполняются от имени тестовых учёток")
    app = FastAPI(**app_configs, lifespan=lifespan)
    # Middleware — снаружи внутрь: старые адреса фронтенда → контекст запроса → CORS → лимит частоты →
    # Idempotency-Key → ручки.
    # add_middleware ставит новый слой снаружи, поэтому порядок вызовов обратный
    app.add_middleware(
        IdempotencyMiddleware, api_prefix=settings.API_PREFIX, resolve_user=user_id_from_authorization
    )
    if rate_limit_settings.RATE_LIMIT_ENABLED:
        app.add_middleware(
            RateLimitMiddleware,
            api_prefix=settings.API_PREFIX,
            resolve_user=user_id_from_authorization,
            settings=rate_limit_settings,
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_origin_regex=LOCAL_ORIGIN_REGEX if settings.ENVIRONMENT.is_local else None,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=settings.CORS_HEADERS,
        # Фронтенд с другого адреса читает эти заголовки ответа: версию заявки, номер запроса…
        expose_headers=["ETag", "X-Request-ID", "Retry-After", "Idempotency-Replayed"],
    )
    app.add_middleware(
        RequestContextMiddleware, api_prefix=settings.API_PREFIX, hsts=settings.ENVIRONMENT.is_deployed
    )
    app.add_middleware(LegacyPathMiddleware, api_prefix=settings.API_PREFIX)  # самый внешний слой
    register_exception_handlers(app)

    api = APIRouter(prefix=settings.API_PREFIX)
    for router in MODULE_ROUTERS:
        _summaries_from_docstrings(router.routes)
        api.include_router(router)
    app.include_router(api)

    app.add_api_route("/health", health, methods=["GET"], tags=["Служебное"], summary="Процесс жив")
    app.add_api_route("/ready", ready, methods=["GET"], tags=["Служебное"], summary="Базы данных доступны")
    _summaries_from_docstrings(app.routes)
    mount_frontend(app)
    return app


def _summaries_from_docstrings(routes: list) -> None:
    """Краткое название операции в Swagger — первая фраза описания ручки, по-русски,
    а не имя функции по-английски («Create Application»)."""
    for route in routes:
        if isinstance(route, APIRoute) and not route.summary and route.description:
            first = " ".join(route.description.split("\n\n")[0].split())  # первый абзац одной строкой
            route.summary = re.split(r"(?<=[^.\s])\.(?:\s|$)|: | — ", first)[0].rstrip(".")


app = create_app()
