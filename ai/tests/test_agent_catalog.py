"""Gemini intake precedes local inference, catalog retrieval and grounded reply."""

import copy

import pytest
from fastapi.testclient import TestClient

import credit_intent.app as api
from credit_intent import chat


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.delenv("CREDIT_AI_API_KEY", raising=False)
    events = []
    slots = {
        "amount": 1_500_000,
        "term_months": 12,
        "legal_form": "ooo",
        "industry": "Торговля",
        "annual_revenue": 24_000_000,
        "business_age_months": 36,
        "collateral": "none",
    }
    payload = {
        "intent": "working_capital",
        "title": "Оборотный кредит",
        "confidence": 0.99,
        "needs_clarification": False,
        "product_hint": "оборотные средства",
        "scores": {"working_capital": 0.99},
        "top2": [],
        "backend": "transformer",
        "slots": slots,
        "missing_slots": [],
        "agent": None,
    }
    catalog = {
        "status": "ok",
        "products": [{"id": "actual-db-id", "name": "Запись БД"}],
    }

    class Classifier:
        def predict_with_agent(self, text, consult):
            assert consult is False
            events.append("classifier")
            return copy.deepcopy(payload)

    monkeypatch.setattr(api, "get_classifier", lambda *args: Classifier())

    def collect(dialogue, known_slots, context):
        events.append("intake")
        return {
            "status": "ok",
            "stage": "ready",
            "content": "Данных достаточно.",
            "goal": "закупку товара",
            "slots": copy.deepcopy(slots),
            "missing_fields": [],
            "unknown_fields": [],
            "model": "test-gemini",
            "error": None,
        }

    def retrieve(intent, actual_slots, **kwargs):
        assert intent == payload["intent"]
        assert all(actual_slots.get(key) == value for key, value in slots.items())
        events.append("catalog")
        return copy.deepcopy(catalog)

    def remote(text, result):
        assert result["catalog"] == catalog
        events.append("remote")
        return {
            "question": "Подобраны продукты из каталога.",
            "followups": [],
            "suggested_intent": result["intent"],
            "reason": "Подбор по известным сведениям",
            "provider": "openai_compatible",
            "model": "test-gemini",
            "status": "ok",
            "referenced_product_ids": ["actual-db-id"],
            "error": None,
        }

    monkeypatch.setattr(chat, "collect", collect)
    monkeypatch.setattr(api, "retrieve_catalog", retrieve)
    monkeypatch.setattr(chat, "retrieve_catalog", retrieve)
    monkeypatch.setattr(chat, "consult", remote)
    return (
        TestClient(api.create_app(chat_mode="intake", backend="transformer")),
        events,
        payload,
        catalog,
    )


def test_confident_intent_also_gets_grounded_consultation(setup):
    client, events, original, catalog = setup
    response = client.post("/predict", json={"text": "На закупку товара"})
    assert response.status_code == 200
    data = response.json()
    assert events == ["intake", "classifier", "catalog", "remote"]
    assert data["stage"] == "ready"
    assert data["intent"] == original["intent"]
    assert data["confidence"] == original["confidence"]
    assert data["catalog"] == catalog
    assert data["agent"]["status"] == "ok"
    assert data["agent"]["referenced_product_ids"] == ["actual-db-id"]


def test_consult_false_never_calls_remote(setup):
    client, events, _, _ = setup
    response = client.post("/predict", json={"text": "На закупку", "consult": False})
    assert response.status_code == 200
    assert events == ["classifier", "catalog"]
    assert response.json()["agent"] is None


def test_remote_unavailable_fails_closed(monkeypatch, setup):
    client, events, _, _ = setup
    from credit_intent.agent import _unavailable

    def unavailable(text, result):
        events.append("remote")
        return _unavailable(result["intent"], "requested-gemini", "timeout")

    monkeypatch.setattr(chat, "consult", unavailable)
    response = client.post("/predict", json={"text": "На закупку"})
    assert response.status_code == 502
    assert response.json() == {"detail": "consultant_unavailable"}
    assert events == ["intake", "classifier", "catalog", "remote"]


def test_catalog_disabled_remains_explicit(monkeypatch, setup):
    client, events, _, _ = setup

    def remote(text, result):
        assert result.get("catalog") is None
        events.append("remote")
        return {
            "question": "Поиск каталога отключён; условия продуктов не проверены.",
            "followups": [],
            "suggested_intent": result["intent"],
            "reason": "",
            "provider": "openai_compatible",
            "model": "test-gemini",
            "status": "ok",
            "referenced_product_ids": [],
            "error": None,
        }

    monkeypatch.setattr(chat, "consult", remote)
    response = client.post(
        "/predict", json={"text": "На закупку", "retrieve_products": False}
    )
    assert response.status_code == 200
    assert events == ["intake", "classifier", "remote"]
    assert response.json()["catalog"] is None


def test_diagnostic_catalog_optout_calls_local_model_only(setup):
    client, events, _, _ = setup
    response = client.post(
        "/predict",
        json={"text": "На закупку", "consult": False, "retrieve_products": False},
    )
    assert response.status_code == 200
    assert events == ["classifier"]
    assert response.json()["agent"] is None and response.json()["catalog"] is None
