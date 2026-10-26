"""THIRD_PARTY_NOTICES.md — сторонние компоненты и их лицензии, из lock-файлов и метаданных пакетов.

Запуск из корня бэкенда, в окружении, куда установлен requirements-dev.lock:
    python tools/third_party_notices.py            # печатает документ
    python tools/third_party_notices.py --write    # обновляет THIRD_PARTY_NOTICES.md

Лицензия пакета — из его метаданных (License-Expression, License или классификатор License ::).
Образы и необязательные компоненты, которых нет в lock-файлах, перечислены в OTHER ниже.
"""

import argparse
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINNED = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)")

# Компоненты не из lock-файлов: образы стенда и то, что подключается по желанию
OTHER = [
    ("Python 3.13 (образ `python:3.13.16-slim-trixie`)", "PSF-2.0", "среда выполнения API, воркера и моков"),
    ("PostgreSQL 17 (образ `postgres:17.11-alpine`)", "PostgreSQL", "база данных стенда"),
    ("Bruno", "MIT", "клиент для коллекции `bruno/`; ставится отдельно, в стенд не входит"),
    ("Ollama", "MIT", "по желанию, профиль `ai` с `OLLAMA_URL`; в стенд не входит"),
    (
        "Qwen2.5 (open weights)",
        "Apache-2.0",
        "по желанию, модель для Ollama; веса в репозиторий и образ не входят",
    ),
]


def pinned(lock: Path) -> dict[str, str]:
    packages = {}
    for line in lock.read_text(encoding="utf-8").splitlines():
        if match := PINNED.match(line):
            packages[match.group(1).lower()] = match.group(2)
    return packages


def license_of(name: str) -> str:
    try:
        meta = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return "не установлен — проверьте вручную"
    if expression := meta.get("License-Expression"):
        return expression
    classifiers = [
        c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")
    ]
    if classifiers:
        return ", ".join(classifiers)
    text = (meta.get("License") or "").strip()
    return text.splitlines()[0][:60] if text else "не указана в метаданных — проверьте вручную"


def home_of(name: str) -> str:
    try:
        meta = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return ""
    for url in meta.get_all("Project-URL") or []:
        label, _, link = url.partition(", ")
        if label.lower() in ("homepage", "home", "source", "repository", "source code"):
            return link
    return meta.get("Home-page") or ""


def table(packages: dict[str, str]) -> list[str]:
    rows = ["| Пакет | Версия | Лицензия | Проект |", "|---|---|---|---|"]
    for name, version in sorted(packages.items()):
        home = home_of(name)
        rows.append(f"| {name} | {version} | {license_of(name)} | {f'<{home}>' if home else ''} |")
    return rows


def document() -> str:
    runtime = pinned(ROOT / "requirements.lock")
    dev = {
        name: version
        for name, version in pinned(ROOT / "requirements-dev.lock").items()
        if name not in runtime
    }
    lines = [
        "# Сторонние компоненты",
        "",
        "Всё, на чём работает бэкенд, — открытое ПО без платных сервисов и закрытых моделей. Список пакетов",
        "строится из lock-файлов и метаданных пакетов: `python tools/third_party_notices.py --write`.",
        "Тексты лицензий — в дистрибутивах пакетов и на страницах проектов.",
        "",
        "## Пакеты в образе (requirements.lock)",
        "",
        *table(runtime),
        "",
        "## Только для разработки и проверок (requirements-dev.lock, в образ не входят)",
        "",
        *table(dev),
        "",
        "## Образы и необязательные компоненты",
        "",
        "| Компонент | Лицензия | Где используется |",
        "|---|---|---|",
        *[f"| {name} | {license_} | {where} |" for name, license_, where in OTHER],
        "",
        "Данные — синтетические, сгенерированы для проекта ([docs/TEST_DATA.md](docs/TEST_DATA.md));",
        "названия компаний и имена людей вымышлены.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="THIRD_PARTY_NOTICES.md из lock-файлов")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    text = document()
    if args.write:
        (ROOT / "THIRD_PARTY_NOTICES.md").write_text(text, encoding="utf-8", newline="\n")
        print("Обновлено: THIRD_PARTY_NOTICES.md")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
