from alembic import context

from app.core.config import settings
from app.core.database import CoreBase
from app.core.migrations import version_table
from migrations.env_common import import_models, run_migrations

# Модели всех модулей — чтобы autogenerate видел их таблицы в metadata БД core
import_models()

# Адрес можно передать в конфиг Alembic (так делают тесты), иначе — из .env
url = context.config.attributes.get("url") or settings.CORE_DATABASE_URL
run_migrations(url, CoreBase.metadata, version_table("core"))
