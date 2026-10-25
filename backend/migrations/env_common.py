"""Общий запуск миграций для обеих БД. Вызывается из migrations/<db>/env.py."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import MetaData, pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine


def run_migrations(database_url: str, target_metadata: MetaData, version_table: str) -> None:
    config = context.config
    if config.config_file_name is not None:
        fileConfig(config.config_file_name)

    def include_name(name: str | None, type_: str, _parent_names: dict) -> bool:
        # autogenerate видит только таблицы моделей: служебные таблицы Data и старую
        # alembic_version прошлой версии бэкенда он не предложит удалить
        return type_ != "table" or name in target_metadata.tables

    options = {
        "target_metadata": target_metadata,
        "version_table": version_table,
        "include_name": include_name,
        # SQLite не умеет ALTER TABLE — для него Alembic пересоздаёт таблицы (batch mode)
        "render_as_batch": database_url.startswith("sqlite"),
    }

    if context.is_offline_mode():
        context.configure(
            url=database_url, literal_binds=True, dialect_opts={"paramstyle": "named"}, **options
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    def do_run_migrations(connection: Connection) -> None:
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()

    async def run_async_migrations() -> None:
        engine = create_async_engine(database_url, poolclass=pool.NullPool)
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
        await engine.dispose()

    asyncio.run(run_async_migrations())
