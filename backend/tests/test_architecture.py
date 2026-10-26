"""Границы монолита (docs/STRUCTURE.md): тест падает, если код нарушит правила слоёв или
обратится к другому модулю в обход его публичного фасада. Тогда модуль уже не вынести в сервис."""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"
MODULES = sorted(p.name for p in (APP / "modules").iterdir() if p.is_dir() and not p.name.startswith("_"))
LAYERS = ("api", "application", "domain", "infrastructure")
WEB = ("fastapi", "starlette")
# Единственное разрешённое обращение к api чужого модуля — проверка входа (CurrentUser)
AUTH_CONTRACT = "app.modules.identity.api.dependencies"


def imports_of(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return names


def starts(name: str, *prefixes: str) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


def module_files() -> list[tuple[str, str, Path]]:
    files = []
    for module in MODULES:
        for layer in LAYERS:
            files += [(module, layer, path) for path in (APP / "modules" / module / layer).rglob("*.py")]
    return files


def violations(module: str, layer: str, path: Path) -> list[str]:
    found = []
    for name in imports_of(path):
        if starts(name, "app.modules"):
            parts = name.split(".")
            other, other_layer = parts[2], parts[3] if len(parts) > 3 else None
            if (
                other != module
                and other_layer in ("api", "infrastructure")
                and not starts(name, AUTH_CONTRACT)
            ):
                found.append(f"{name}: чужой модуль — только через его application или domain")
            if other == module and layer == "domain" and other_layer != "domain":
                found.append(f"{name}: domain не зависит от остальных слоёв")
            if layer in ("application", "infrastructure") and other_layer == "api":
                found.append(f"{name}: {layer} не зависит от api")
            if layer == "infrastructure" and other_layer == "application":
                found.append(f"{name}: infrastructure не зависит от application")
        if layer == "domain" and starts(name, *WEB, "sqlalchemy", "httpx", "alembic", "app.integrations"):
            found.append(f"{name}: domain — чистые правила, без веба, БД и сети")
        if layer == "domain" and starts(name, "app.core.database", "app.core.config"):
            found.append(f"{name}: domain не знает о базе и настройках")
        if layer in ("application", "infrastructure") and starts(name, *WEB):
            found.append(f"{name}: веб-фреймворк — только в api")
    return found


@pytest.mark.parametrize(("module", "layer", "path"), module_files(), ids=lambda v: getattr(v, "name", v))
def test_layer_rules(module: str, layer: str, path: Path):
    assert violations(module, layer, path) == []


def test_core_and_integrations_know_nothing_about_modules():
    for folder in ("core", "integrations"):
        for path in (APP / folder).rglob("*.py"):
            bad = [name for name in imports_of(path) if starts(name, "app.modules", "app.cli", "app.main")]
            assert bad == [], f"{path.relative_to(APP)}: {bad}"


def test_product_code_does_not_depend_on_mocks_or_synthetic_data():
    """Внешние источники бэкенд знает только по HTTP; синтетический мир — только команда
    заливки демо-данных (app/cli). Мок-сервисы, в свою очередь, не лезут в код бэкенда."""
    for folder in ("modules", "core", "integrations"):
        for path in (APP / folder).rglob("*.py"):
            bad = [name for name in imports_of(path) if starts(name, "mocks", "synthetic")]
            assert bad == [], f"{path.relative_to(APP)}: {bad}"
    for path in (APP.parent / "mocks").rglob("*.py"):
        assert [name for name in imports_of(path) if starts(name, "app")] == [], path.name


def test_scoring_does_not_know_credit_decisions():
    """Кейс: скоринг даёт только оценку риска, решение принимает отдельная кредитная логика.
    decisions может читать результат scoring, обратного направления нет."""
    for path in (APP / "modules" / "scoring").rglob("*.py"):
        bad = [name for name in imports_of(path) if starts(name, "app.modules.decisions")]
        assert bad == [], f"{path.relative_to(APP)}: {bad}"


def test_modules_depend_on_each_other_without_cycles():
    graph: dict[str, set[str]] = {module: set() for module in MODULES}
    for module, _layer, path in module_files():
        for name in imports_of(path):
            if starts(name, "app.modules") and not starts(name, AUTH_CONTRACT):
                other = name.split(".")[2]
                if other != module:
                    graph[module].add(other)

    visiting, done = set(), set()

    def visit(module: str, chain: list[str]) -> None:
        assert module not in visiting, "цикл зависимостей: " + " → ".join([*chain, module])
        if module in done:
            return
        visiting.add(module)
        for other in graph[module]:
            visit(other, [*chain, module])
        visiting.discard(module)
        done.add(module)

    for module in MODULES:
        visit(module, [])
    # Ожидаемый порядок: журнал аудита — сквозной и ни от кого не зависит; identity и companies —
    # основа (companies пишут в журнал), консультации — вершина
    assert graph["audit"] == set()
    assert graph["companies"] <= {"audit"}
    assert "consultations" not in set().union(*(graph[m] for m in MODULES if m != "consultations"))
