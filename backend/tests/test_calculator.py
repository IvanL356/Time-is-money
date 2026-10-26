"""Кредитный калькулятор: аннуитет, график, диапазон ставки продукта."""

import pytest
from httpx import AsyncClient

from app.modules.recommendations.domain.calculator import schedule


@pytest.mark.parametrize(
    ("amount", "rate", "term"), [(1_000_000, 12, 12), (3_500_000, 21.5, 36), (500_000, 9, 1)]
)
def test_schedule_repays_exactly(amount: int, rate: float, term: int):
    rows = schedule(amount, rate, term)
    assert len(rows) == term
    assert sum(row.principal for row in rows) == amount
    assert rows[-1].balance == 0
    assert all(row.payment == row.principal + row.interest for row in rows)


async def test_calculator_with_product_range(client: AsyncClient):
    resp = await client.post(
        "/api/v1/calculator", json={"amount": 3_000_000, "term_months": 24, "product_slug": "working-capital"}
    )
    assert resp.status_code == 200, "калькулятор открыт без входа"
    body = resp.json()
    assert (body["best"]["rate"], body["worst"]["rate"]) == (18.0, 24.0)
    assert body["best"]["monthly_payment"] < body["worst"]["monthly_payment"]
    assert body["best"]["overpayment"] == body["best"]["total_payment"] - 3_000_000
    assert body["warnings"] == [] and body["schedule"] is None


async def test_calculator_warns_about_product_limits(client: AsyncClient):
    body = (
        await client.post(
            "/api/v1/calculator",
            json={"amount": 50_000, "term_months": 48, "product_slug": "overdraft", "with_schedule": True},
        )
    ).json()
    assert len(body["warnings"]) == 2
    assert len(body["schedule"]) == 48


async def test_calculator_own_rate_and_errors(client: AsyncClient):
    body = (
        await client.post("/api/v1/calculator", json={"amount": 1_000_000, "term_months": 12, "rate": 12})
    ).json()
    assert body["best"] == body["worst"] and body["best"]["monthly_payment"] == 88_849
    resp = await client.post("/api/v1/calculator", json={"amount": 1_000_000, "term_months": 12})
    assert resp.status_code == 422
    resp = await client.post(
        "/api/v1/calculator", json={"amount": 1, "term_months": 12, "product_slug": "nope"}
    )
    assert (resp.status_code, resp.json()["code"]) == (404, "credit_product_not_found")
