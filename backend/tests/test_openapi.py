"""docs/openapi.json — контракт для фронтенда и коллекции Bruno: совпадает с кодом и описан по-русски."""

import json
import re

from app.cli.openapi import DOC, generated
from app.core.config import OPENAPI_TAGS


def operations():
    for path, methods in json.loads(generated())["paths"].items():
        for method, operation in methods.items():
            yield f"{method.upper()} {path}", operation


def test_openapi_doc_is_up_to_date():
    assert DOC.read_text(encoding="utf-8") == generated(), "обновите схему: python -m app.cli.openapi --write"


def test_every_operation_is_described_in_russian():
    known_tags = {tag["name"] for tag in OPENAPI_TAGS}
    for name, operation in operations():
        assert re.search("[а-яё]", operation["summary"], re.IGNORECASE), (
            f"{name}: краткое название не по-русски"
        )
        assert operation.get("description"), f"{name}: нет описания (docstring ручки)"
        assert set(operation["tags"]) <= known_tags, f"{name}: группа без описания в OPENAPI_TAGS"


def test_api_is_versioned():
    paths = json.loads(generated())["paths"]
    assert all(path.startswith("/api/v1/") or path in ("/health", "/ready") for path in paths)
