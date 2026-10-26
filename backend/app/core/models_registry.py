"""Загрузка моделей всех модулей в metadata.

Таблицы модулей связаны внешними ключами (заявка → пользователь, решение → оценка риска).
SQLAlchemy разрешает такой ключ, только если модели обоих модулей загружены. API загружает их
через роутеры модулей (app/main.py); воркеру, миграциям и другим командам нужен этот вызов —
иначе первая же запись в заявку падает с NoReferencedTableError.
"""

import importlib
from pathlib import Path

MODULES_DIR = Path(__file__).resolve().parents[1] / "modules"
# Таблицы ядра (не модулей): ключи идемпотентности
CORE_MODEL_MODULES = ("app.core.idempotency",)


def load_all_models() -> list[str]:
    """Импортирует модели ядра и всех модулей (app/modules/*/infrastructure/models.py). Новый
    модуль подхватывается сам — список вести не нужно."""
    names = [
        *CORE_MODEL_MODULES,
        *(
            f"app.modules.{path.parent.parent.name}.infrastructure.models"
            for path in sorted(MODULES_DIR.glob("*/infrastructure/models.py"))
        ),
    ]
    for name in names:
        importlib.import_module(name)
    return names
