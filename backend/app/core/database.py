"""Подключения к БД — общая инфраструктура для модулей.

Баз две, и это разные базы, а не схемы одной (docs/DATABASE.md): core — пользователи, компании,
консультации; catalog — кредитные продукты. Между ними нет внешних ключей и общих транзакций,
поэтому каждую базу при распиле монолита можно отдать своему сервису.
"""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated

from fastapi import Depends
from sqlalchemy import JSON, BigInteger, DateTime, Integer, MetaData, event, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import settings

# Имена ограничений и индексов совпадают с DDL в docs/sql: users_email_key, company_members_user_id_fkey…
NAMING_CONVENTION = {
    "ix": "%(table_name)s_%(column_0_N_name)s_idx",
    "uq": "%(table_name)s_%(column_0_N_name)s_key",
    "ck": "%(table_name)s_%(constraint_name)s_check",
    "fk": "%(table_name)s_%(column_0_N_name)s_fkey",
    "pk": "%(table_name)s_pkey",
}

core_engine = create_async_engine(settings.CORE_DATABASE_URL, pool_pre_ping=True)
catalog_engine = create_async_engine(settings.CATALOG_DATABASE_URL, pool_pre_ping=True)


def _sqlite_foreign_keys_on(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# SQLite по умолчанию не проверяет внешние ключи: без этого не работают каскадное удаление
# и защита «консультация — только о своей компании». В PostgreSQL ключи проверяются всегда.
for _engine in (core_engine, catalog_engine):
    if _engine.dialect.name == "sqlite":
        event.listen(_engine.sync_engine, "connect", _sqlite_foreign_keys_on)

CoreSessionFactory = async_sessionmaker(core_engine, expire_on_commit=False)
CatalogSessionFactory = async_sessionmaker(catalog_engine, expire_on_commit=False)


class CoreBase(DeclarativeBase):
    """Таблицы БД core."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class CatalogBase(DeclarativeBase):
    """Таблицы БД catalog."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# В PostgreSQL — JSONB (индексируется, быстрее), в SQLite — обычный JSON
JsonType = JSON().with_variant(JSONB(), "postgresql")

# Ключ, растущий по порядку вставки, — для журналов и очередей, которые читаются строго по порядку.
# В SQLite автоинкремент есть только у INTEGER PRIMARY KEY, в PostgreSQL — BIGSERIAL
SerialId = BigInteger().with_variant(Integer, "sqlite")


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    # Строки, которые пишет приложение, получают время с микросекундами (порядок «новые сверху»
    # устойчив и в SQLite, где CURRENT_TIMESTAMP — до секунды); вставки Data — время из БД
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), onupdate=utcnow
    )


def str_enum(enum_cls: type[StrEnum]) -> SAEnum:
    """StrEnum в БД — varchar со значениями enum; допустимые значения проверяет CHECK в модели."""
    return SAEnum(
        enum_cls,
        native_enum=False,
        length=32,
        values_callable=lambda e: [member.value for member in e],
    )


def check_in(column: str, enum_cls: type[StrEnum]) -> str:
    """Условие CHECK «значение из перечисления»: legal_form IN ('ip', 'ooo')."""
    return f"{column} IN ({', '.join(repr(member.value) for member in enum_cls)})"


async def get_core_session() -> AsyncGenerator[AsyncSession]:
    async with CoreSessionFactory() as session:
        yield session


async def get_catalog_session() -> AsyncGenerator[AsyncSession]:
    async with CatalogSessionFactory() as session:
        yield session


CoreDb = Annotated[AsyncSession, Depends(get_core_session)]
CatalogDb = Annotated[AsyncSession, Depends(get_catalog_session)]
