"""Коллекция Bruno (bruno/) не расходится с API: каждый запрос — существующая ручка из OpenAPI,
файлы разбираются, тела запросов — корректный JSON. Сама коллекция запускается против живого
стенда: Bruno → Open Collection → bruno/, окружение local (docs/RUN.md)."""

import json
import re
from pathlib import Path

import pytest

from app.cli.openapi import generated

COLLECTION = Path(__file__).resolve().parents[1] / "bruno"
METHODS = ("get", "post", "patch", "put", "delete")
BLOCK_START = re.compile(r"^([a-z][a-z:-]*) \{$")


def parse(path: Path) -> dict[str, list[str]]:
    """Блоки .bru верхнего уровня: имя → строки содержимого (без отступа в два пробела)."""
    blocks, name, lines = {}, None, []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if name is None:
            if not raw.strip():
                continue
            match = BLOCK_START.match(raw)
            assert match, f"{path.name}: ожидалось начало блока, а не «{raw}»"
            name, lines = match.group(1), []
        elif raw == "}":
            assert name not in blocks, f"{path.name}: блок {name} дважды"
            blocks[name], name = lines, None
        else:
            assert raw.startswith("  ") or not raw.strip(), f"{path.name}: строка блока {name} без отступа"
            lines.append(raw[2:])
    assert name is None, f"{path.name}: блок {name} не закрыт"
    return blocks


def fields(lines: list[str]) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in lines if ": " in line)


REQUESTS = sorted(path for path in COLLECTION.rglob("*.bru") if path.parent.name != "environments")


def operations() -> list[tuple[str, re.Pattern]]:
    paths = json.loads(generated())["paths"]
    return [
        (method, re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", path) + "$"))
        for path, methods in paths.items()
        for method in methods
    ]


def test_collection_and_environment():
    assert json.loads((COLLECTION / "bruno.json").read_text(encoding="utf-8"))["type"] == "collection"
    env = fields(parse(COLLECTION / "environments" / "local.bru")["vars"])
    assert env["baseUrl"] == "http://127.0.0.1:8000"
    assert len(REQUESTS) >= 20


@pytest.mark.parametrize("path", REQUESTS, ids=lambda path: f"{path.parent.name}/{path.stem}")
def test_request_matches_api(path: Path):
    blocks = parse(path)
    meta = fields(blocks["meta"])
    assert meta["name"] == path.stem and meta["type"] == "http" and meta["seq"].isdigit()

    (method,) = [name for name in blocks if name in METHODS]
    request = fields(blocks[method])
    assert request["url"].startswith("{{baseUrl}}/")
    url = request["url"].removeprefix("{{baseUrl}}").split("?")[0]
    concrete = re.sub(r"\{\{\w+\}\}", "x", url)
    assert any(m == method and pattern.match(concrete) for m, pattern in operations()), (
        f"{method} {url} нет в API"
    )

    if request["auth"] == "bearer":
        assert re.fullmatch(r"\{\{\w+Token\}\}", fields(blocks["auth:bearer"])["token"])
    if request["body"] == "json":
        text = "\n".join(blocks["body:json"])
        text = re.sub(r'"[^"]*\{\{\w+\}\}[^"]*"', '"x"', text)  # переменная внутри строки
        json.loads(re.sub(r"\{\{\w+\}\}", "[]", text))  # переменная вместо значения — массив хешей
    assert "tests" in blocks, "у запроса — проверка ответа"
