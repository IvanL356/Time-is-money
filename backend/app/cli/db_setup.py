"""Подготовка баз данных одной командой (запускать из корня проекта):

    python -m app.cli.db_setup            # базы из .env (по умолчанию PostgreSQL), данные не трогает
    python -m app.cli.db_setup --demo     # то же + демо-данные (для своей локальной базы)
    python -m app.cli.db_setup --sqlite   # без PostgreSQL: локальные SQLite-файлы + демо-данные

1. Создаёт .env из .env.example, если его нет (со случайным JWT_SECRET).
2. Для PostgreSQL проверяет, что сервер доступен, и создаёт базы, если их нет;
   для SQLite создаёт папку под файлы.
3. Применяет миграции обеих баз и проверяет, что в каталоге есть все нужные колонки.
4. С --demo или --sqlite заливает демо-данные: каталог, демо-пользователя и его компании,
   синтетический мир — компании сценариев и тестовые учётные записи (docs/TEST_DATA.md).

Повторный запуск безопасен: существующие базы и данные не трогает, только догоняет миграции.
"""

import argparse
import asyncio
import re
import secrets
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic_settings import BaseSettings

# app.core.config здесь на уровне модуля не импортируем: настройки читаются из .env при импорте,
# поэтому .env должен быть готов (создан / переключён на SQLite) раньше
ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
SQLITE_URLS = {
    "CORE_DATABASE_URL": "sqlite+aiosqlite:///./data/alfa_core.db",
    "CATALOG_DATABASE_URL": "sqlite+aiosqlite:///./data/alfa_catalog.db",
}

POSTGRES_UNREACHABLE = """\
PostgreSQL не отвечает на {where} — сервер не установлен или не запущен.

Что сделать (одно из):
  1. Установить PostgreSQL 17. В установщике задайте пароль пользователя postgres
     и впишите его в .env (строки CORE_DATABASE_URL и CATALOG_DATABASE_URL):
         winget install -e --id PostgreSQL.PostgreSQL.17 --interactive
  2. PostgreSQL установлен, но служба остановлена — запустить (PowerShell от администратора):
         Start-Service postgresql-x64-17
  3. Работать без PostgreSQL, на локальных SQLite-файлах:
         python -m app.cli.db_setup --sqlite"""


class SetupError(Exception):
    """Понятная ошибка подготовки: печатаем текст без трейсбека."""


def ensure_env_file() -> None:
    if ENV_FILE.exists() or not ENV_EXAMPLE.exists():
        return  # без .env.example (например, в Docker) настройки приходят из переменных окружения
    secret = secrets.token_urlsafe(48)
    text = re.sub(
        r"^JWT_SECRET=.*$",
        lambda _: f"JWT_SECRET={secret}",
        ENV_EXAMPLE.read_text(encoding="utf-8"),
        flags=re.M,
    )
    ENV_FILE.write_text(text, encoding="utf-8")
    print("Создан .env из .env.example (JWT_SECRET сгенерирован)")


def switch_env_to_sqlite() -> None:
    text = ENV_FILE.read_text(encoding="utf-8-sig")
    for key, url in SQLITE_URLS.items():
        line = f"{key}={url}"
        text = re.sub(rf"^{key}=", f"# {key}=", text, flags=re.M)  # выключаем текущие значения
        text, enabled = re.subn(
            rf"^# {re.escape(line)}[ \t]*$", lambda _, line=line: line, text, count=1, flags=re.M
        )
        if not enabled:
            text = text.rstrip("\n") + f"\n{line}\n"
    ENV_FILE.write_text(text, encoding="utf-8")
    print("В .env включены SQLite-базы (папка data/), строки PostgreSQL закомментированы")


def load_settings() -> "BaseSettings":
    from pydantic import ValidationError

    try:
        from app.core.config import settings
    except ValidationError as exc:
        fields = ", ".join(str(error["loc"][0]) for error in exc.errors())
        raise SetupError(
            f"В .env не хватает или неверно заданы: {fields}.\n"
            "Сравните .env с .env.example — в новых версиях переменные могли поменяться."
        ) from exc
    return settings


def ensure_sqlite_dir(url: str) -> None:
    """SQLite создаёт файл базы сам, а папку — нет."""
    from sqlalchemy.engine import make_url

    database = make_url(url).database
    if database and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)


async def _connect_postgres(db_url, database: str):
    """Подключение asyncpg с понятными ошибками. Отсутствие базы отдаём вызывающему как есть."""
    import asyncpg

    host, port = db_url.host or "localhost", db_url.port or 5432
    where = f"{host}:{port}"
    try:
        return await asyncpg.connect(
            host=host,
            port=port,
            user=db_url.username,
            password=db_url.password,
            database=database,
            timeout=10,
        )
    except OSError as exc:  # отказ в подключении, таймаут, неизвестный хост
        raise SetupError(POSTGRES_UNREACHABLE.format(where=where)) from exc
    except asyncpg.InvalidPasswordError as exc:
        raise SetupError(
            f"PostgreSQL на {where} не принял пароль пользователя «{db_url.username}».\n"
            "Впишите пароль, заданный при установке PostgreSQL, в CORE_DATABASE_URL и CATALOG_DATABASE_URL\n"
            "в .env: postgresql+asyncpg://postgres:ВАШ_ПАРОЛЬ@localhost:5432/..."
        ) from exc
    except asyncpg.InvalidCatalogNameError:
        raise  # такой базы нет — решает вызывающий
    except asyncpg.PostgresError as exc:
        raise SetupError(f"PostgreSQL на {where} отклонил подключение: {exc}") from exc


async def ensure_postgres_database(url: str) -> str:
    """Проверяет сервер PostgreSQL и создаёт базу из url, если её нет. Возвращает, что сделано."""
    import asyncpg
    from sqlalchemy.engine import make_url

    db_url = make_url(url)
    if not db_url.database:
        raise SetupError(f"В адресе БД {db_url.render_as_string()} не указано имя базы")

    # Сначала — в саму базу: если её уже создали (например, Data-специалист), доступ
    # к служебной базе postgres не нужен
    try:
        connection = await _connect_postgres(db_url, db_url.database)
    except asyncpg.InvalidCatalogNameError:
        pass
    else:
        await connection.close()
        return "уже есть"

    # Базы нет — создаём через служебную базу postgres, она есть на любом сервере
    server = await _connect_postgres(db_url, "postgres")
    try:
        quoted_name = '"' + db_url.database.replace('"', '""') + '"'
        await server.execute(f"CREATE DATABASE {quoted_name}")
        return "создана"
    except asyncpg.DuplicateDatabaseError:
        return "уже есть"  # её успели создать параллельно
    except asyncpg.InsufficientPrivilegeError as exc:
        raise SetupError(
            f"У пользователя «{db_url.username}» нет прав создать базу {db_url.database}.\n"
            "Создайте её вручную (например, в pgAdmin) или укажите в .env пользователя postgres."
        ) from exc
    finally:
        await server.close()


def run_migrations() -> None:
    from alembic import command

    from app.core.migrations import DATABASES, alembic_config

    for section in DATABASES:
        command.upgrade(alembic_config(section), "head")


async def missing_catalog_columns() -> list[str]:
    """Колонки, которые ждёт бэкенд, но которых нет в credit_products (таблицу ведёт Data)."""
    from sqlalchemy import inspect

    from app.core.database import catalog_engine
    from app.modules.catalog.infrastructure.models import CreditProduct

    async with catalog_engine.connect() as connection:
        present = await connection.run_sync(
            lambda sync: {column["name"] for column in inspect(sync).get_columns("credit_products")}
        )
    await catalog_engine.dispose()
    return [column.name for column in CreditProduct.__table__.columns if column.name not in present]


async def seed_demo():
    from app.cli.seed import seed_demo as seed
    from app.core.database import catalog_engine, core_engine

    try:
        return await seed()
    finally:
        await catalog_engine.dispose()
        await core_engine.dispose()


async def count_data() -> tuple[int, int]:
    """Сколько уже есть продуктов в каталоге и компаний."""
    from sqlalchemy import func, select

    from app.core.database import CatalogSessionFactory, CoreSessionFactory, catalog_engine, core_engine
    from app.modules.catalog.infrastructure.models import CreditProduct
    from app.modules.companies.infrastructure.models import Company

    async with CatalogSessionFactory() as session:
        products = await session.scalar(select(func.count()).select_from(CreditProduct))
    async with CoreSessionFactory() as session:
        companies = await session.scalar(select(func.count()).select_from(Company))
    await catalog_engine.dispose()
    await core_engine.dispose()
    return products or 0, companies or 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.db_setup", description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--sqlite",
        action="store_true",
        help="переключить .env на локальные SQLite-файлы (без PostgreSQL); включает --demo",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="залить демо-данные (каталог, демо-пользователь с компаниями, синтетический мир "
        "с тестовыми учётными записями всех ролей) — только для своей локальной базы, не для общей",
    )
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # наши строки не перемешиваются с логами Alembic

    from sqlalchemy.engine import make_url

    try:
        ensure_env_file()
        if args.sqlite:
            switch_env_to_sqlite()
        settings = load_settings()

        urls = {"core": settings.CORE_DATABASE_URL, "catalog": settings.CATALOG_DATABASE_URL}
        for section, url in urls.items():
            safe_url = make_url(url).render_as_string(hide_password=True)
            if url.startswith("postgresql"):
                print(f"БД {section}: {asyncio.run(ensure_postgres_database(url))} — {safe_url}")
            else:
                ensure_sqlite_dir(url)
                print(f"БД {section}: {safe_url}")

        run_migrations()
        if missing := asyncio.run(missing_catalog_columns()):
            raise SetupError(
                "В таблице credit_products нет колонок, которые нужны бэкенду: " + ", ".join(missing) + ".\n"
                "Сверьте таблицу с docs/sql/catalog_schema.sql."
            )
        # Демо — только по явной просьбе: на общей базе каталог и показатели ведёт Data
        if args.demo or args.sqlite:
            from app.cli.seed import demo_settings

            summary = asyncio.run(seed_demo())
            data = (
                f"загружены демо-данные (продуктов в каталоге — {summary.products}, компаний — "
                f"{summary.demo_companies + summary.synthetic_companies}, "
                f"учётных записей — {summary.accounts + 1}).\n"
                f"Тестовые учётные записи — docs/TEST_DATA.md; демо-пользователь прошлой версии — "
                f"{demo_settings.DEMO_USER_EMAIL}; пароль у всех — DEMO_USER_PASSWORD"
            )
        else:
            products, companies = asyncio.run(count_data())
            data = f"данные не трогали (продуктов в каталоге — {products}, компаний — {companies})"
            if not products:
                data += (
                    ".\nКаталог заполняет Data (docs/DATABASE.md). "
                    "Для своей локальной базы: python -m app.cli.db_setup --demo"
                )
    except SetupError as exc:
        print(f"\nОшибка: {exc}", file=sys.stderr)
        return 1

    print(f"\nГотово: таблицы созданы, {data}.")
    if sys.stdout.isatty():  # в контейнере сервер запускается сам — подсказка только в терминале
        print("Запуск сервера: python -m uvicorn app.main:app --reload  →  http://127.0.0.1:8000/docs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
