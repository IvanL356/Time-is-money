from alembic import context

from app.core.config import settings
from app.core.database import CatalogBase
from app.core.migrations import version_table
from app.modules.catalog.infrastructure import models as _catalog_models  # noqa: F401
from migrations.env_common import run_migrations

# Адрес можно передать в конфиг Alembic (так делают тесты), иначе — из .env
url = context.config.attributes.get("url") or settings.CATALOG_DATABASE_URL
run_migrations(url, CatalogBase.metadata, version_table("catalog"))
