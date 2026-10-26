import uuid
from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.database import core_engine
from app.modules.consultations.domain.stub_agent import extract_loan_params
from app.modules.consultations.domain.values import ExtractedLoanParams


@pytest.mark.parametrize(
    ("text_", "expected"),
    [
        ("нужно 3 млн на закупку товара на 2 года", (3_000_000, 24, "working_capital")),
        ("500 тыс. на кассовый разрыв, 6 месяцев", (500_000, 6, "cash_gap")),
        ("хочу купить станок за 1,5 млн", (1_500_000, None, "equipment")),
    ],
)
def test_extract_loan_params(text_: str, expected: tuple):
    params = extract_loan_params(text_, ExtractedLoanParams())
    assert (params.amount, params.term_months, params.purpose) == expected


async def fetch(query: str, **params) -> list:
    async with core_engine.connect() as connection:
        return list((await connection.execute(text(query), params)).all())


async def test_consultation_collects_params_and_logs_recommendation(
    demo_client: AsyncClient, companies: dict
):
    company = companies["ООО «СтройДом»"]
    consultation = (
        await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})
    ).json()
    assert (consultation["title"], consultation["strategy"]) == ("Консультация", None)
    url = f"/api/v1/consultations/{consultation['id']}/messages"

    first = (await demo_client.post(url, json={"content": "Нужно 3 млн на закупку товара"})).json()
    assert "срок" in first["assistant_message"]["content"]
    assert "recommendations" not in first["assistant_message"]["payload"]

    second = (await demo_client.post(url, json={"content": "На 2 года"})).json()["assistant_message"]
    assert second["content"] == "Подобрал варианты для компании ООО «СтройДом»:"
    assert second["payload"]["extracted"] == {
        "amount": 3_000_000,
        "term_months": 24,
        "purpose": "working_capital",
    }
    items = second["payload"]["recommendations"]["items"]
    assert items

    history = (await demo_client.get(url)).json()
    assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]

    # Журнал для аналитики: кто отвечал, как быстро и что было в подборе
    message_id = uuid.UUID(second["id"]).hex
    [(agent, latency)] = await fetch(
        "SELECT agent, latency_ms FROM consultation_messages WHERE id = :id", id=message_id
    )
    assert agent == "stub_v0" and latency >= 0
    runs = await fetch(
        "SELECT id, amount, term_months, purpose, has_collateral, scorer "
        "FROM recommendation_runs WHERE message_id = :id",
        id=message_id,
    )
    assert [run[1:] for run in runs] == [(3_000_000, 24, "working_capital", False, "rule_based_v1")]
    logged = await fetch(
        "SELECT rank, product_slug FROM recommendation_items WHERE run_id = :id ORDER BY rank", id=runs[0][0]
    )
    assert logged == [(rank, item["product"]["slug"]) for rank, item in enumerate(items, start=1)]


async def test_strategy_button_gets_advice(demo_client: AsyncClient, companies: dict):
    company = companies["Кофейня «Зерно»"]
    consultation = (
        await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})
    ).json()

    resp = await demo_client.post(
        f"/api/v1/consultations/{consultation['id']}/strategy", json={"strategy": "balance"}
    )
    assert resp.status_code == 200
    exchange = resp.json()
    assert exchange["user_message"]["content"] == "Выбираю стратегию «Найти баланс»"
    assert exchange["user_message"]["strategy"] == "balance"
    advice = exchange["assistant_message"]["content"]
    # Совет учитывает вид деятельности и ПМкМ компании — выбор сферы в интерфейсе не нужен
    assert advice.startswith("Кофейня «Зерно» — общественное питание.")
    assert "+7,8%" in advice
    assert "больше подходит" not in advice  # выбрана рекомендованная стратегия

    assert (await demo_client.get(f"/api/v1/consultations/{consultation['id']}")).json()[
        "strategy"
    ] == "balance"


async def test_other_strategy_than_recommended(demo_client: AsyncClient, companies: dict):
    company = companies["Кофейня «Зерно»"]
    consultation = (
        await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})
    ).json()
    url = f"/api/v1/consultations/{consultation['id']}/strategy"

    advice = (await demo_client.post(url, json={"strategy": "growth"})).json()["assistant_message"]["content"]
    assert "По ПМкМ компании больше подходит «Найти баланс»" in advice
    assert "Стратегия «Нарастить выручку»" in advice

    # Сменить стратегию — тот же запрос; в журнале остаются оба выбора
    await demo_client.post(url, json={"strategy": "profitability"})
    assert (await demo_client.get(f"/api/v1/consultations/{consultation['id']}")).json()[
        "strategy"
    ] == "profitability"
    history = (await demo_client.get(f"/api/v1/consultations/{consultation['id']}/messages")).json()
    assert [m["strategy"] for m in history if m["role"] == "user"] == ["growth", "profitability"]


async def test_strategy_needs_company(auth_client: AsyncClient):
    consultation = (await auth_client.post("/api/v1/consultations", json={})).json()
    resp = await auth_client.post(
        f"/api/v1/consultations/{consultation['id']}/strategy", json={"strategy": "growth"}
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == "consultation_company_required"


async def test_unknown_strategy_is_rejected(demo_client: AsyncClient, companies: dict):
    company = companies["Магазин «Уют»"]
    consultation = (
        await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})
    ).json()
    resp = await demo_client.post(
        f"/api/v1/consultations/{consultation['id']}/strategy", json={"strategy": "invest"}
    )
    assert resp.status_code == 422
    assert [error["field"] for error in resp.json()["errors"]] == ["strategy"]


async def test_list_shows_newest_first_and_tracks_activity(auth_client: AsyncClient):
    first = (await auth_client.post("/api/v1/consultations", json={"title": "Первая"})).json()
    second = (await auth_client.post("/api/v1/consultations", json={"title": "Вторая"})).json()
    assert [c["id"] for c in (await auth_client.get("/api/v1/consultations")).json()] == [
        second["id"],
        first["id"],
    ]

    await auth_client.post(f"/api/v1/consultations/{first['id']}/messages", json={"content": "Привет"})
    updated = (await auth_client.get(f"/api/v1/consultations/{first['id']}")).json()
    assert datetime.fromisoformat(updated["updated_at"]) > datetime.fromisoformat(updated["created_at"])
