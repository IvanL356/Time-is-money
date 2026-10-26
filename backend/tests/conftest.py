import os

# Тесты не зависят от локального .env (в CI его нет): свои SQLite-файлы, свой секрет,
# встроенные заглушки вместо модели, тестовый демо-пользователь
os.environ["ENVIRONMENT"] = "testing"
os.environ["API_PREFIX"] = "/api/v1"
os.environ["FRONTEND_DIST_DIR"] = ""
os.environ["CORE_DATABASE_URL"] = "sqlite+aiosqlite:///./test_core.db"
os.environ["CATALOG_DATABASE_URL"] = "sqlite+aiosqlite:///./test_catalog.db"
os.environ["JWT_SECRET"] = "test-only-jwt-secret-long-enough-for-hs256"
os.environ["SCORER_BACKEND"] = "rule_based"
os.environ["ASSISTANT_BACKEND"] = "stub"
os.environ["DEMO_USER_EMAIL"] = "demo-owner@example.com"
os.environ["DEMO_USER_PASSWORD"] = "demo-password-123"
os.environ["RATE_LIMIT_ENABLED"] = "false"  # тесты входят десятки раз подряд; лимит — в test_cross_cutting.py

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from httpx import ASGITransport, AsyncClient

from app.cli.seed import seed_demo
from app.core.database import catalog_engine, core_engine
from app.core.migrations import DATABASES, alembic_config
from app.integrations.external.client import ExternalSources, set_external_sources_factory
from app.main import app
from mocks.config import MockConfig
from mocks.main import create_app as create_mocks_app
from synthetic.config import world_from_settings

TEST_DBS = [Path("test_core.db"), Path("test_catalog.db")]
PASSWORD = "secret123"

# Внешние источники в тестах — мок-сервис в том же процессе: без сети и без задержек.
# Таймаут клиента меньше «зависания» мока — так проверяется реакция на таймаут
MOCKS = create_mocks_app(
    world_from_settings(), MockConfig(LATENCY_MS=0, JITTER_MS=0, TIMEOUT_DELAY_MS=300, FAULT_SEED=1)
)


def in_process_sources() -> ExternalSources:
    return ExternalSources(
        "http://mocks", timeout=0.1, retries=1, backoff=0, max_wait=0, transport=ASGITransport(app=MOCKS)
    )


set_external_sources_factory(in_process_sources)


async def _seed() -> None:
    await seed_demo()
    # соединения привязаны к временному event loop
    await catalog_engine.dispose()
    await core_engine.dispose()


def _remove_test_dbs() -> None:
    for db in TEST_DBS:
        db.unlink(missing_ok=True)


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    _remove_test_dbs()
    # Схема создаётся теми же миграциями, что и в проде — заодно проверяем их.
    # Фикстура синхронная: migrations/env_common.py сам вызывает asyncio.run()
    for section in DATABASES:
        command.upgrade(alembic_config(section), "head")
    asyncio.run(_seed())
    yield
    _remove_test_dbs()


@pytest.fixture(scope="session", autouse=True)
async def dispose_engines() -> AsyncIterator[None]:
    # Закрываем соединения до удаления файлов баз (на Windows открытый файл не удалить)
    yield
    await core_engine.dispose()
    await catalog_engine.dispose()


@pytest.fixture(scope="session")
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> AsyncClient:
    """Отдельный клиент с токеном пользователя."""
    resp = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)


async def new_user_client(client: AsyncClient, name: str = "Иван Петров") -> AsyncClient:
    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    await client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": name})
    return await login(client, email)


@pytest.fixture
async def auth_client(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Свежий пользователь без компаний."""
    async with await new_user_client(client) as c:
        yield c


@pytest.fixture
async def stranger(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Ещё один пользователь — для проверок изоляции."""
    async with await new_user_client(client, "Чужой") as c:
        yield c


@pytest.fixture
async def demo_client(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Демо-пользователь — владелец трёх демо-компаний (app/modules/companies/infrastructure/seed_data.py)."""
    async with await login(client, os.environ["DEMO_USER_EMAIL"], os.environ["DEMO_USER_PASSWORD"]) as c:
        yield c


@pytest.fixture
async def companies(demo_client: AsyncClient) -> dict[str, dict]:
    """Компании демо-пользователя по названию. Тесты их только читают."""
    return {company["name"]: company for company in (await demo_client.get("/api/v1/companies")).json()}


@pytest.fixture
async def mocks_control() -> AsyncIterator[AsyncClient]:
    """Управление сбоями мок-сервиса; после теста настройки сбрасываются."""
    async with AsyncClient(transport=ASGITransport(app=MOCKS), base_url="http://mocks") as control:
        yield control
        await control.post("/_control/reset")
