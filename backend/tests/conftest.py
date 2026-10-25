import os

# Тесты не зависят от локального .env (в CI его нет): свои SQLite-файлы,
# встроенные заглушки вместо модели
os.environ["ENVIRONMENT"] = "testing"
os.environ["API_PREFIX"] = "/api"
os.environ["ASSISTANT_PREFIX"] = "/assistant"
os.environ["FRONTEND_DIST_DIR"] = ""
os.environ["CORE_DATABASE_URL"] = "sqlite+aiosqlite:///./test_core.db"
os.environ["CATALOG_DATABASE_URL"] = "sqlite+aiosqlite:///./test_catalog.db"
os.environ["SCORER_BACKEND"] = "rule_based"
os.environ["ASSISTANT_BACKEND"] = "stub"

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from httpx import ASGITransport, AsyncClient

from app.cli.seed import seed_demo
from app.core.database import catalog_engine, core_engine
from app.core.migrations import DATABASES, alembic_config
from app.main import app

TEST_DBS = [Path("test_core.db"), Path("test_catalog.db")]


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
    """Клиент без гостевой сессии: справочные ручки /api открыты и так."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def guest_session(client: AsyncClient) -> str:
    """Как фронтенд: POST /assistant/guest-session без тела — токен сессии."""
    resp = await client.post("/assistant/guest-session", json={})
    assert resp.status_code == 201, resp.text
    return resp.json()["access_token"]


async def new_guest_client(client: AsyncClient) -> AsyncClient:
    """Отдельный клиент со своей гостевой сессией."""
    headers = {"Authorization": f"Bearer {await guest_session(client)}"}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers)


@pytest.fixture
async def guest(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Свежая гостевая сессия без диалогов."""
    async with await new_guest_client(client) as c:
        yield c


@pytest.fixture
async def stranger(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """Ещё одна гостевая сессия — для проверок изоляции."""
    async with await new_guest_client(client) as c:
        yield c


@pytest.fixture
async def companies(client: AsyncClient) -> dict[str, dict]:
    """Демо-компании по коду: cafe, build, shop (app/modules/companies/infrastructure/seed_data.py)."""
    return {company["slug"]: company for company in (await client.get("/api/companies")).json()}
