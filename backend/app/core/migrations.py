"""Состояние схемы БД: применены ли миграции. Используют main.py (предупреждение при старте)
и app/cli/db_setup.py. У каждой базы своё дерево миграций и своя таблица версий."""

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from alembic.config import Config
    from sqlalchemy.ext.asyncio import AsyncEngine

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "alembic.ini"
# Секция alembic.ini → база. Таблица версий: alembic_version_<секция>
DATABASES = ("core", "catalog")


def version_table(section: str) -> str:
    return f"alembic_version_{section}"


def alembic_config(section: str) -> "Config":
    from alembic.config import Config

    return Config(str(ALEMBIC_INI), ini_section=section)


async def schema_problem(engine: "AsyncEngine", section: str) -> str | None:
    """Что мешает работать с БД: недоступна или отстаёт от миграций. None — всё в порядке."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(alembic_config(section)).get_current_head()
    options = {"version_table": version_table(section)}
    try:
        async with asyncio.timeout(5), engine.connect() as connection:
            current = await connection.run_sync(
                lambda sync_connection: MigrationContext.configure(
                    sync_connection, opts=options
                ).get_current_revision()
            )
    except TimeoutError:
        return "недоступна (нет ответа за 5 с)"
    except Exception as exc:
        return f"недоступна ({type(exc).__name__}: {exc})"
    if current != head:
        return "не применены миграции"
    return None
