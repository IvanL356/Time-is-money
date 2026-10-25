# Модели всех модулей БД core — чтобы autogenerate видел их таблицы
from alembic import context

from app.core.config import settings
from app.core.database import CoreBase
from app.core.migrations import version_table
from app.modules.companies.infrastructure import models as _companies_models  # noqa: F401
from app.modules.consultations.infrastructure import models as _consultations_models  # noqa: F401
from app.modules.guests.infrastructure import models as _guests_models  # noqa: F401
from migrations.env_common import run_migrations

# Адрес можно передать в конфиг Alembic (так делают тесты), иначе — из .env
url = context.config.attributes.get("url") or settings.CORE_DATABASE_URL
run_migrations(url, CoreBase.metadata, version_table("core"))
