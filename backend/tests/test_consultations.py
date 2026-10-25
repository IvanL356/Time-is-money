"""Чат с ассистентом по контракту фронтенда (README фронтенда, раздел «API-контракт»):
POST /assistant/chats {company_id: "cafe"} → POST /assistant/chats/{id}/messages {content}."""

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
        ("нужно 3 млн на закупку товара на 2 года", (3_000_000, 24, "working_capital", None)),
        ("500 тыс. на кассовый разрыв, 6 месяцев", (500_000, 6, "cash_gap", None)),
        ("хочу купить станок за 1,5 млн, без залога", (1_500_000, None, "equipment", False)),
    ],
)
def test_extract_loan_params(text_: str, expected: tuple):
    params = extract_loan_params(text_, ExtractedLoanParams())
    assert (params.amount, params.term_months, params.purpose, params.has_collateral) == expected


async def fetch(query: str, **params) -> list:
    async with core_engine.connect() as connection:
        return list((await connection.execute(text(query), params)).all())


async def test_chat_by_company_code_as_frontend_does(guest: AsyncClient, companies: dict):
    resp = await guest.post("/assistant/chats", json={"company_id": "build"})
    assert resp.status_code == 201
    chat = resp.json()
    assert (chat["company_id"], chat["title"], chat["strategy"]) == (
        companies["build"]["id"],
        "Консультация",
        None,
    )
    url = f"/assistant/chats/{chat['id']}/messages"

    first = (await guest.post(url, json={"content": "Нужно 3 млн на закупку товара"})).json()
    payload = first["assistant_message"]["payload"]
    assert "срок" in first["assistant_message"]["content"]
    assert payload["stage"] == "collecting"
    assert payload["decision"]["missing"] == ["срок кредита"]
    assert payload["extracted"]["amount"] == 3_000_000
    assert "recommendations" not in payload
    # Сведения о бизнесе для «Деталей подбора» — из базы, у компании их не спрашиваем
    assert payload["business"] == {
        "legal_form": "ooo",
        "industry": "Строительство и ремонт",
        "annual_revenue": 27_428_571,
        "business_age_months": 64,
    }

    second = (await guest.post(url, json={"content": "На 2 года"})).json()["assistant_message"]
    assert second["content"] == "Подобрал варианты для компании ООО «СтройДом»:"
    payload = second["payload"]
    assert payload["extracted"] == {
        "amount": 3_000_000,
        "term_months": 24,
        "purpose": "Пополнение оборотных средств",  # фронтенд показывает цель как есть
        "purpose_code": "working_capital",
        "has_collateral": None,
    }
    assert (payload["stage"], payload["decision"]["missing"]) == ("ready", [])
    items = payload["recommendations"]["items"]
    assert 1 <= len(items) <= 5
    for item in items:  # поля карточки «Детали подбора»
        assert item["product"]["name"] and item["estimated_rate"] > 0 and item["monthly_payment"] > 0
        assert isinstance(item["reasons"], list) and isinstance(item["warnings"], list)

    history = (await guest.get(url)).json()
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
    assert [run[1:] for run in runs] == [(3_000_000, 24, "working_capital", False, "rule_based_v0")]
    logged = await fetch(
        "SELECT rank, product_slug FROM recommendation_items WHERE run_id = :id ORDER BY rank", id=runs[0][0]
    )
    assert logged == [(rank, item["product"]["slug"]) for rank, item in enumerate(items, start=1)]


async def test_chat_without_company_still_recommends(guest: AsyncClient):
    """Страница «Кредитный ассистент» открывает чат без компании: подбор по каталогу, а чего
    о бизнесе не знаем — честно в предупреждениях, а не отказом."""
    chat = (await guest.post("/assistant/chats", json={})).json()
    assert chat["company_id"] is None
    reply = (
        await guest.post(
            f"/assistant/chats/{chat['id']}/messages",
            json={"content": "Нужно 500 тыс. на кассовый разрыв на 6 месяцев"},
        )
    ).json()["assistant_message"]
    payload = reply["payload"]
    assert payload["business"] is None
    items = payload["recommendations"]["items"]
    assert items
    assert any("Выручка неизвестна" in warning for warning in items[0]["warnings"])


async def test_unknown_company_and_blank_message(guest: AsyncClient):
    resp = await guest.post("/assistant/chats", json={"company_id": "bakery"})
    assert (resp.status_code, resp.json()["code"]) == (404, "company_not_found")

    chat = (await guest.post("/assistant/chats", json={"company_id": "cafe"})).json()
    resp = await guest.post(f"/assistant/chats/{chat['id']}/messages", json={"content": "   "})
    assert resp.status_code == 422
    assert [error["field"] for error in resp.json()["errors"]] == ["content"]
    resp = await guest.post(f"/assistant/chats/{uuid.uuid4()}/messages", json={"content": "Привет"})
    assert (resp.status_code, resp.json()["code"]) == (404, "chat_not_found")


async def test_strategy_button_gets_advice(guest: AsyncClient):
    chat = (await guest.post("/assistant/chats", json={"company_id": "cafe"})).json()

    resp = await guest.post(f"/assistant/chats/{chat['id']}/strategy", json={"strategy": "growth"})
    assert resp.status_code == 200
    exchange = resp.json()
    assert exchange["user_message"]["content"] == "Выбираю стратегию «Нарастить выручку»"
    assert exchange["user_message"]["strategy"] == "growth"
    advice = exchange["assistant_message"]["content"]
    # Совет учитывает вид деятельности и ПМкМ компании — выбор сферы в интерфейсе не нужен
    assert advice.startswith("Кофейня «Зерно» — общественное питание.")
    assert "+8,2%" in advice
    assert "больше подходит" not in advice  # выбрана рекомендованная стратегия
    assert exchange["assistant_message"]["payload"]["stage"] == "strategy"

    assert (await guest.get(f"/assistant/chats/{chat['id']}")).json()["strategy"] == "growth"


async def test_other_strategy_than_recommended(guest: AsyncClient):
    chat = (await guest.post("/assistant/chats", json={"company_id": "cafe"})).json()
    url = f"/assistant/chats/{chat['id']}/strategy"

    advice = (await guest.post(url, json={"strategy": "balance"})).json()["assistant_message"]["content"]
    assert "По ПМкМ компании больше подходит «Нарастить выручку»" in advice
    assert "Стратегия «Найти баланс»" in advice

    # Сменить стратегию — тот же запрос; в журнале остаются оба выбора
    await guest.post(url, json={"strategy": "profitability"})
    assert (await guest.get(f"/assistant/chats/{chat['id']}")).json()["strategy"] == "profitability"
    history = (await guest.get(f"/assistant/chats/{chat['id']}/messages")).json()
    assert [m["strategy"] for m in history if m["role"] == "user"] == ["balance", "profitability"]


async def test_strategy_needs_company(guest: AsyncClient):
    chat = (await guest.post("/assistant/chats", json={})).json()
    resp = await guest.post(f"/assistant/chats/{chat['id']}/strategy", json={"strategy": "growth"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "chat_company_required"


async def test_unknown_strategy_is_rejected(guest: AsyncClient):
    chat = (await guest.post("/assistant/chats", json={"company_id": "shop"})).json()
    resp = await guest.post(f"/assistant/chats/{chat['id']}/strategy", json={"strategy": "invest"})
    assert resp.status_code == 422
    assert [error["field"] for error in resp.json()["errors"]] == ["strategy"]


async def test_list_shows_newest_first_and_tracks_activity(guest: AsyncClient):
    first = (await guest.post("/assistant/chats", json={"title": "Первая"})).json()
    second = (await guest.post("/assistant/chats", json={"title": "Вторая"})).json()
    assert [c["id"] for c in (await guest.get("/assistant/chats")).json()] == [second["id"], first["id"]]

    await guest.post(f"/assistant/chats/{first['id']}/messages", json={"content": "Привет"})
    updated = (await guest.get(f"/assistant/chats/{first['id']}")).json()
    assert datetime.fromisoformat(updated["updated_at"]) > datetime.fromisoformat(updated["created_at"])
