"""Матрица прав: кто какие ручки вызывает — одной таблицей на все роли.

Роли: без входа, клиент (собственник сценариев), посторонний клиент, менеджер и аналитик банка.
Права внутри компании (бухгалтер, сотрудник) — tests/test_applications.py и test_company_members.py."""

import os

import pytest
from httpx import AsyncClient

from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_decisions import submit_scenario

PASSWORD = os.environ["DEMO_USER_PASSWORD"]


@pytest.fixture
async def users(client: AsyncClient, stranger: AsyncClient):
    clients = {"anonymous": client, "stranger": stranger}
    for name in ("owner", "manager", "analyst"):
        clients[name] = await login(client, f"{name}@{TEST_DOMAIN}", PASSWORD)
    yield clients
    for name in ("owner", "manager", "analyst"):
        await clients[name].aclose()


async def test_permission_matrix(users: dict[str, AsyncClient]):
    review = await submit_scenario(users["owner"], 4)  # у менеджера
    app_url, bank_url = f"/api/v1/applications/{review['id']}", f"/api/v1/bank/applications/{review['id']}"
    new_company = {"legal_form": "ooo", "name": "ООО «Чужая роль»", "activity": "Торговля"}
    decision = {"outcome": "reject", "comment": "Проверка прав: отказ без оснований"}
    calculation = {"amount": 3_000_000, "term_months": 24, "product_slug": "working-capital"}

    # (роль, метод, адрес, тело) → (статус, код ошибки или None)
    matrix = [
        # Клиентский кабинет
        ("anonymous", "GET", "/api/v1/companies", None, 401, "not_authenticated"),
        ("owner", "GET", app_url, None, 200, None),
        ("stranger", "GET", app_url, None, 404, "application_not_found"),
        ("manager", "GET", app_url, None, 404, "application_not_found"),
        ("manager", "POST", "/api/v1/companies", new_company, 403, "client_only"),
        ("analyst", "POST", "/api/v1/consultations", {}, 403, "client_only"),
        ("manager", "GET", "/api/v1/companies", None, 200, None),
        # Рабочее место банка
        ("anonymous", "GET", "/api/v1/bank/applications", None, 401, "not_authenticated"),
        ("owner", "GET", "/api/v1/bank/applications", None, 403, "bank_staff_only"),
        ("owner", "GET", bank_url, None, 403, "bank_staff_only"),
        ("owner", "POST", f"{bank_url}/take", None, 403, "bank_staff_only"),
        ("manager", "GET", "/api/v1/bank/applications", None, 200, None),
        ("analyst", "GET", bank_url, None, 200, None),
        ("analyst", "POST", f"{bank_url}/take", None, 403, "manager_only"),
        ("analyst", "POST", f"{bank_url}/decision", decision, 403, "manager_only"),
        ("manager", "POST", f"{bank_url}/decision", decision, 409, "not_assignee"),
        ("owner", "GET", "/api/v1/bank/rules", None, 403, "bank_staff_only"),
        ("analyst", "GET", "/api/v1/bank/rules", None, 200, None),
        # Журнал аудита — только аналитику
        ("anonymous", "GET", "/api/v1/bank/audit", None, 401, "not_authenticated"),
        ("owner", "GET", "/api/v1/bank/audit", None, 403, "bank_staff_only"),
        ("manager", "GET", "/api/v1/bank/audit", None, 403, "analyst_only"),
        ("analyst", "GET", "/api/v1/bank/audit", None, 200, None),
        ("analyst", "GET", "/api/v1/bank/audit/verify", None, 200, None),
        # Уведомления — свои у каждого
        ("anonymous", "GET", "/api/v1/notifications", None, 401, "not_authenticated"),
        ("manager", "GET", "/api/v1/notifications", None, 200, None),
        ("owner", "GET", "/api/v1/notifications", None, 200, None),
        # Без входа — только каталог и калькулятор
        ("anonymous", "GET", "/api/v1/credits/products", None, 200, None),
        ("anonymous", "POST", "/api/v1/calculator", calculation, 200, None),
    ]
    mismatches = []
    for role, method, url, body, status, code in matrix:
        resp = await users[role].request(method, url, json=body)
        got = (resp.status_code, resp.json().get("code") if resp.status_code >= 400 else None)
        if got != (status, code):
            mismatches.append(f"{role} {method} {url}: ждали {(status, code)}, получили {got}")
    assert mismatches == []
