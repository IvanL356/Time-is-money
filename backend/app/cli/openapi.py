"""Схема OpenAPI для фронтенда и коллекций запросов — в docs/openapi.json:

    python -m app.cli.openapi            # печатает схему
    python -m app.cli.openapi --write    # обновляет docs/openapi.json

Тест сверяет файл с кодом: поменяли ручку — обновите файл этой командой. Префикс в файле —
всегда /api/v1 (контракт), даже если в локальном .env задан другой API_PREFIX.
"""

import argparse
import json
import os
import sys
from pathlib import Path

os.environ["API_PREFIX"] = "/api/v1"  # переменная окружения важнее .env: схема — по контракту

from app.main import app

DOC = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def generated() -> str:
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Схема OpenAPI в docs/openapi.json")
    parser.add_argument("--write", action="store_true", help="записать в docs/openapi.json")
    args = parser.parse_args()
    if args.write:
        DOC.write_text(generated(), encoding="utf-8", newline="\n")
        print(f"Обновлено: {DOC}")
    else:
        sys.stdout.write(generated())


if __name__ == "__main__":
    main()
