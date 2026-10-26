"""Каталог открыт без входа. Data пишет credit_products напрямую — база сама отбрасывает неверные строки."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import catalog_engine


async def test_catalog_is_public(client: AsyncClient):
    resp = await client.get("/api/v1/credits/products", params={"purpose": "equipment"})
    assert resp.status_code == 200
    assert {p["slug"] for p in resp.json()} >= {"leasing"}

    product = resp.json()[0]
    assert (await client.get(f"/api/v1/credits/products/{product['id']}")).json()["slug"] == product["slug"]
    resp = await client.get(f"/api/v1/credits/products/{uuid.uuid4()}")
    assert (resp.status_code, resp.json()["code"]) == (404, "credit_product_not_found")


COLUMNS = (
    "id", "slug", "name", "product_type", "description", "min_amount", "max_amount",
    "min_term_months", "max_term_months", "rate_from", "rate_to", "requires_collateral",
    "min_business_age_months", "min_annual_revenue", "legal_forms", "purposes", "decision_days", "is_active",
)  # fmt: skip
INSERT = text(
    f"INSERT INTO credit_products ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)})"
)


def product(**overrides) -> dict:
    row = {
        "id": uuid.uuid4().hex,  # SQLite хранит UUID как 32 hex-символа; в PostgreSQL — gen_random_uuid()
        "slug": f"check-{uuid.uuid4().hex[:8]}",
        "name": "Проверочный продукт",
        "product_type": "leasing",
        "description": "Строка для проверки ограничений",
        "min_amount": 100_000,
        "max_amount": 1_000_000,
        "min_term_months": 6,
        "max_term_months": 36,
        "rate_from": 15.0,
        "rate_to": 20.0,
        "requires_collateral": False,
        "min_business_age_months": 0,
        "min_annual_revenue": 0,
        "legal_forms": '["ip", "ooo"]',
        "purposes": '["equipment"]',
        "decision_days": 1,
        "is_active": False,  # не попадёт в каталог других тестов
    }
    return row | overrides


async def test_valid_direct_insert_is_accepted():
    async with catalog_engine.begin() as connection:
        await connection.execute(INSERT, product())


@pytest.mark.parametrize(
    "broken",
    [
        {"product_type": "mortgage"},  # нет такого типа
        {"min_amount": 0},
        {"min_amount": 2_000_000},  # больше max_amount
        {"min_term_months": 0},
        {"min_term_months": 48},  # больше max_term_months
        {"rate_from": -1.0},
        {"rate_from": 25.0},  # больше rate_to
        {"min_business_age_months": -1},
        {"min_annual_revenue": -1},
        {"decision_days": -1},
    ],
)
async def test_broken_rows_are_rejected_by_database(broken: dict):
    with pytest.raises(IntegrityError):
        async with catalog_engine.begin() as connection:
            await connection.execute(INSERT, product(**broken))
