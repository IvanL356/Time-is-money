import socket
import sqlite3
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.cli import db_setup
from app.cli.db_setup import SetupError, ensure_postgres_database
from app.cli.seed import seed_companies, seed_credit_products
from app.core.database import CatalogSessionFactory, CoreSessionFactory, catalog_engine, core_engine
from app.core.migrations import alembic_config, schema_problem
from app.modules.catalog.infrastructure.models import CreditProduct
from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.companies.infrastructure.models import Company, CompanyFinance
from app.modules.companies.infrastructure.seed_data import DEMO_COMPANIES

ROOT = Path(__file__).resolve().parent.parent


def free_port() -> int:
    """Порт, на котором точно никто не слушает."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_switch_env_to_sqlite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env = tmp_path / ".env"
    env.write_text((ROOT / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(db_setup, "ENV_FILE", env)

    for _ in range(2):  # повторный запуск ничего не ломает
        db_setup.switch_env_to_sqlite()
        active = [line for line in env.read_text(encoding="utf-8").splitlines() if "DATABASE_URL=" in line]
        assert [line for line in active if not line.startswith("#")] == [
            "CORE_DATABASE_URL=sqlite+aiosqlite:///./data/alfa_core.db",
            "CATALOG_DATABASE_URL=sqlite+aiosqlite:///./data/alfa_catalog.db",
        ]
        assert all(line.startswith("# ") for line in active if "postgresql" in line)


def test_env_file_created_from_example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env = tmp_path / ".env"
    monkeypatch.setattr(db_setup, "ENV_FILE", env)
    monkeypatch.setattr(db_setup, "ENV_EXAMPLE", ROOT / ".env.example")

    db_setup.ensure_env_file()
    text = env.read_text(encoding="utf-8")
    assert text == (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "JWT_SECRET" not in text, "входа по паролю нет — секрет для токенов не нужен"

    env.write_text("ASSISTANT_BACKEND=stub\n", encoding="utf-8")
    db_setup.ensure_env_file()
    assert env.read_text(encoding="utf-8") == "ASSISTANT_BACKEND=stub\n", "существующий .env не трогаем"


def test_sqlite_folder_is_created(tmp_path: Path):
    db_setup.ensure_sqlite_dir(f"sqlite+aiosqlite:///{(tmp_path / 'data' / 'core.db').as_posix()}")
    assert (tmp_path / "data").is_dir()


async def test_unreachable_postgres_explains_what_to_do():
    url = f"postgresql+asyncpg://postgres:postgres@127.0.0.1:{free_port()}/alfa_core"
    with pytest.raises(SetupError) as error:
        await ensure_postgres_database(url)
    assert "не отвечает" in str(error.value)
    assert "--sqlite" in str(error.value)


class FakeServer:
    """Подмена asyncpg: сервер с набором существующих баз; доступ к служебной postgres — по флагу."""

    def __init__(self, existing: set[str], postgres_allowed: bool = True) -> None:
        self.existing = existing
        self.postgres_allowed = postgres_allowed
        self.connected_to: list[str] = []
        self.executed: list[str] = []

    async def connect(self, **kwargs):
        database = kwargs["database"]
        self.connected_to.append(database)
        if database == "postgres" and not self.postgres_allowed:
            raise asyncpg.InsufficientPrivilegeError('permission denied for database "postgres"')
        if database != "postgres" and database not in self.existing:
            raise asyncpg.InvalidCatalogNameError(f'database "{database}" does not exist')
        return self

    async def execute(self, query: str) -> None:
        self.executed.append(query)

    async def close(self) -> None:
        pass


async def test_creates_missing_database(monkeypatch: pytest.MonkeyPatch):
    server = FakeServer(existing={"alfa_catalog"})
    monkeypatch.setattr(asyncpg, "connect", server.connect)

    url = "postgresql+asyncpg://postgres:secret@localhost:5432/{}"
    assert await ensure_postgres_database(url.format("alfa_core")) == "создана"
    assert await ensure_postgres_database(url.format("alfa_catalog")) == "уже есть"
    assert server.executed == ['CREATE DATABASE "alfa_core"']


async def test_existing_database_needs_no_access_to_postgres(monkeypatch: pytest.MonkeyPatch):
    # Как на сервере Data: базы созданы заранее, к служебной базе postgres доступа нет
    server = FakeServer(existing={"alfa_core"}, postgres_allowed=False)
    monkeypatch.setattr(asyncpg, "connect", server.connect)

    assert await ensure_postgres_database("postgresql+asyncpg://app:secret@db:5432/alfa_core") == "уже есть"
    assert server.connected_to == ["alfa_core"]


async def test_wrong_password_explained(monkeypatch: pytest.MonkeyPatch):
    async def reject(**_):
        raise asyncpg.InvalidPasswordError('password authentication failed for user "postgres"')

    monkeypatch.setattr(asyncpg, "connect", reject)
    with pytest.raises(SetupError, match="не принял пароль"):
        await ensure_postgres_database("postgresql+asyncpg://postgres:wrong@localhost:5432/alfa_core")


async def test_schema_problem(tmp_path: Path):
    # Тестовые базы мигрированы в conftest — проблем нет
    assert await schema_problem(core_engine, "core") is None
    assert await schema_problem(catalog_engine, "catalog") is None
    assert await db_setup.missing_catalog_columns() == []

    empty = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}")
    unreachable = create_async_engine(f"postgresql+asyncpg://postgres:postgres@127.0.0.1:{free_port()}/x")
    try:
        assert await schema_problem(empty, "core") == "не применены миграции"
        assert (await schema_problem(unreachable, "catalog")).startswith("недоступна")
    finally:
        await empty.dispose()
        await unreachable.dispose()


async def test_demo_seed_is_idempotent():
    # conftest уже залил демо — повторная заливка обновляет строки, а не дублирует
    slugs = [company["slug"] for company in DEMO_COMPANIES]
    async with CoreSessionFactory() as session:
        await seed_companies(session)
        companies = await session.scalar(select(func.count()).where(Company.slug.in_(slugs)))
        finances = await session.scalar(
            select(func.count()).select_from(CompanyFinance).join(Company).where(Company.slug.in_(slugs))
        )
    assert companies == len(DEMO_COMPANIES)
    assert finances == sum(len(company["finances"]) for company in DEMO_COMPANIES)


async def test_demo_catalog_replaces_previous_demo_products():
    # Продукты прошлого демо-набора (business-card и т. п.) в подборе не участвуют
    async with CatalogSessionFactory() as session:
        session.add(CreditProduct(**CREDIT_PRODUCTS[0] | {"slug": "business-card", "name": "Старая карта"}))
        await session.commit()
        await seed_credit_products(session)
        active = set(
            await session.scalars(select(CreditProduct.slug).where(CreditProduct.is_active.is_(True)))
        )
    assert active == {product["slug"] for product in CREDIT_PRODUCTS}


# --- Каталог уже существует у Data: миграция его подхватывает, а не пересоздаёт ------------


def migrate_catalog(db: Path) -> None:
    config = alembic_config("catalog")
    config.attributes["url"] = f"sqlite+aiosqlite:///{db.as_posix()}"
    command.upgrade(config, "head")


def test_catalog_from_previous_backend_is_renamed(tmp_path: Path):
    db = tmp_path / "old_catalog.db"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE credit_product (id CHAR(32) PRIMARY KEY, slug VARCHAR(64))")
        connection.execute("INSERT INTO credit_product VALUES ('a1', 'leasing')")
        connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32))")  # старое дерево миграций
        connection.execute("INSERT INTO alembic_version VALUES ('93b611989fd6')")

    migrate_catalog(db)
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT slug FROM credit_products").fetchall() == [("leasing",)]
        assert connection.execute("SELECT version_num FROM alembic_version_catalog").fetchall() == [
            ("ca7a1092e5f1",)
        ]
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "credit_product" not in tables


def test_catalog_filled_by_data_is_left_as_is(tmp_path: Path):
    db = tmp_path / "data_catalog.db"
    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE credit_products (id CHAR(32) PRIMARY KEY, slug VARCHAR(64), extra TEXT)"
        )
        connection.executemany(
            "INSERT INTO credit_products VALUES (?, ?, ?)", [("a1", "leasing", "x"), ("b2", "overdraft", "y")]
        )

    migrate_catalog(db)
    migrate_catalog(db)  # повторный запуск безопасен
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT count(*), max(extra) FROM credit_products").fetchone() == (2, "y")


# --- Прошлая версия с пользователями: миграция сохраняет компании и показатели Data ------------


def test_core_upgrade_from_accounts_version_keeps_companies(tmp_path: Path):
    db = tmp_path / "old_core.db"
    config = alembic_config("core")
    config.attributes["url"] = f"sqlite+aiosqlite:///{db.as_posix()}"
    command.upgrade(config, "c0a1f2e3d4b5")  # схема с users и owner_id
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, full_name) VALUES ('u1', 'a@b.c', 'x', 'А')"
        )
        connection.execute(
            "INSERT INTO companies (id, owner_id, legal_form, name, activity) "
            "VALUES ('c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1', 'u1', 'ip', 'Кофейня «Зерно»', 'Кафе')"
        )
        connection.execute(
            "INSERT INTO company_finances (company_id, month, revenue, profit) "
            "VALUES ('c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1', '2026-09-01', 100, 10)"
        )

    command.upgrade(config, "head")
    with sqlite3.connect(db) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        companies = connection.execute("SELECT slug, name FROM companies").fetchall()
        finances = connection.execute("SELECT count(*) FROM company_finances").fetchone()[0]
    assert "users" not in tables and "guest_sessions" in tables
    assert companies == [("company-c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1", "Кофейня «Зерно»")]
    assert finances == 1
