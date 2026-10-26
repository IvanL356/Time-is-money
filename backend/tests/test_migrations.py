"""Миграции: схема совпадает с моделями, владельцы переносятся в участников, откат работает."""

import sqlite3
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.core.database import CoreBase, core_engine
from app.core.migrations import alembic_config, version_table
from migrations.env_common import import_models

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "c0a1f2e3d4b5"  # схема до кредитного конвейера: компании с owner_id


async def test_models_match_migrations():
    """Модели и миграции описывают одну схему: autogenerate не предлагает изменений."""
    assert "app.modules.applications.infrastructure.models" in import_models()

    def diff(sync_connection) -> list:
        context = MigrationContext.configure(
            sync_connection, opts={"version_table": version_table("core"), "compare_type": True}
        )
        return compare_metadata(context, CoreBase.metadata)

    async with core_engine.connect() as connection:
        assert await connection.run_sync(diff) == []


def migrate(db: Path, revision: str, *, down: bool = False) -> None:
    config = alembic_config("core")
    config.attributes["url"] = f"sqlite+aiosqlite:///{db.as_posix()}"
    (command.downgrade if down else command.upgrade)(config, revision)


def columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def test_owner_becomes_member_and_back(tmp_path: Path):
    db = tmp_path / "core.db"
    migrate(db, BASELINE)
    user, company, consultation = (uuid.uuid4().hex for _ in range(3))
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO users (id, email, password_hash, full_name) "
            "VALUES (?, 'old@example.com', 'x', 'Старый')",
            (user,),
        )
        connection.execute(
            "INSERT INTO companies (id, owner_id, legal_form, name, activity) "
            "VALUES (?, ?, 'ip', 'Пекарня', 'Выпечка')",
            (company, user),
        )
        connection.execute(
            "INSERT INTO consultations (id, user_id, company_id, title) VALUES (?, ?, ?, 'Старая')",
            (consultation, user, company),
        )

    migrate(db, "head")
    with sqlite3.connect(db) as connection:
        assert connection.execute(
            "SELECT company_id, user_id, role, can_submit FROM company_members"
        ).fetchall() == [(company, user, "owner", 1)]
        assert "owner_id" not in columns(connection, "companies")
        assert {"inn", "ogrn", "registration_date", "okved"} <= columns(connection, "companies")
        assert connection.execute("SELECT role FROM users").fetchall() == [("client",)]
        assert connection.execute("SELECT id FROM consultations").fetchall() == [(consultation,)]

    migrate(db, BASELINE, down=True)
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT id, owner_id FROM companies").fetchall() == [(company, user)]
        assert connection.execute("SELECT id FROM consultations").fetchall() == [(consultation,)]
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not {"company_members", "applications", "audit_log"} & tables
        assert "role" not in columns(connection, "users")


@pytest.mark.parametrize("section", ["core", "catalog"])
def test_one_chain_of_migrations(section: str):
    """Ровно одна «голова» и уникальные номера ревизий. Лишний файл из другой ветки с тем же
    номером (так уже было после слияния) ломает `alembic upgrade head` при старте api."""
    script = ScriptDirectory.from_config(alembic_config(section))
    revisions = [
        line.split("=", 1)[1].split("'")[1]
        for path in (ROOT / "migrations" / section / "versions").glob("*.py")
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("revision")
    ]
    assert len(revisions) == len(set(revisions)), f"номер ревизии повторяется: {sorted(revisions)}"
    assert len(script.get_heads()) == 1, f"несколько голов: {script.get_heads()}"
