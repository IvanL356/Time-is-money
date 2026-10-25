"""Neural serving contract and catalog integration without credential endpoints."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from credit_intent.app import create_app, get_classifier

ROOT = Path(__file__).resolve().parents[1]


def test_invalid_backend_rejected():
    with pytest.raises(ValueError, match="backend"):
        create_app(backend="invalid")


def test_neural_api_and_slots(monkeypatch):
    pytest.importorskip("torch")
    model = ROOT / "models/rubert-tiny2-v2"
    if not (model / "config.json").exists():
        pytest.skip("train neural checkpoint first")
    monkeypatch.delenv("CREDIT_CATALOG_URL", raising=False)
    get_classifier.cache_clear()
    with TestClient(create_app(model, backend="transformer")) as client:
        health = client.get("/health").json()
        assert health["backend"] == "transformer"
        response = client.post("/predict", json={
            "text": "Нужен оборотный кредит 1.5 млн на закупку товара на 12 месяцев",
            "consult": False,
        })
        assert response.status_code == 200
        result = response.json()
        assert result["backend"] == "transformer"
        assert result["intent"] == "working_capital"
        assert result["slots"]["amount"] == 1500000
        assert result["slots"]["term_months"] == 12
        assert result["catalog"]["status"] == "not_configured"
        assert result["agent"] is None
        assert abs(sum(result["scores"].values()) - 1) < 1e-5
        assert client.post("/predict", json={"text": " "}).status_code == 422
        assert client.post("/predict", json={"text": "x" * 4001}).status_code == 422


def test_api_passes_model_uncertainty_to_catalog(monkeypatch):
    calls = []

    class Classifier:
        def predict_with_agent(self, text, consult):
            return dict(intent="investment", title="Инвестиционный кредит", confidence=.41,
                        needs_clarification=True, product_hint="уточнить цель",
                        scores={"investment": .41, "working_capital": .39, "consultation": .2},
                        top2=[], backend="transformer", slots={"amount": 1500000},
                        missing_slots=[], agent=None)

    def retrieve(intent, slots, *, needs_clarification):
        calls.append((intent, slots, needs_clarification))
        return {"status": "needs_clarification", "products": []}

    monkeypatch.setattr("credit_intent.app.get_classifier", lambda *args: Classifier())
    monkeypatch.setattr("credit_intent.app.retrieve_catalog", retrieve)
    with TestClient(create_app(backend="transformer")) as client:
        result = client.post("/predict", json={"text": "оборудование или закуп", "consult": False})
        assert result.status_code == 200
        assert result.json()["catalog"]["products"] == []
        assert calls == [("investment", {"amount": 1500000}, True)]
        calls.clear()
        client.post("/predict", json={"text": "оборудование", "consult": False, "retrieve_products": False})
        assert calls == []


@pytest.mark.parametrize("text, amount, revenue", [
    ("Нужен оборотный кредит 1.5 млн на 12 месяцев", 1500000, None),
    ("Кассовый разрыв: нужен кредит 800 тыс", 800000, None),
    ("Выручка 3 млн, нужен кредит 1 млн", 1000000, 3000000),
    ("Кредит 1 млн, оборот 5 млн в месяц", 1000000, 5000000),
    ("Оборотный кредит на 2 млн, выручка 4 млн", 2000000, 4000000),
    ("Средний доход 3 млн в месяц, нужно 1 млн", 1000000, 3000000),
])
def test_catalog_amount_is_not_confused_with_revenue(text, amount, revenue):
    from credit_intent.slots import extract_slots
    slots = extract_slots(text)["slots"]
    assert slots["amount"] == amount
    assert slots["monthly_revenue"] == revenue


def test_explicit_annual_revenue_is_not_multiplied_by_twelve():
    from credit_intent.slots import extract_slots
    result = extract_slots("Годовая выручка 24 млн, нужен кредит 1.5 млн")
    assert result["slots"]["annual_revenue"] == 24000000
    assert result["slots"]["monthly_revenue"] is None
    assert result["slots"]["amount"] == 1500000
    assert "monthly_revenue" not in result["missing_slots"]


@pytest.mark.parametrize("text, age, term", [
    ("ИП работает 3 года, нужен кредит на 24 месяца", 36, 24),
    ("Нужен кредит на 24 месяца. ИП работает 3 года", 36, 24),
    ("Бизнесу 3 года, нужен кредит на закупку товара", 36, None),
])
def test_catalog_term_is_not_business_age(text, age, term):
    from credit_intent.slots import extract_slots
    slots = extract_slots(text)["slots"]
    assert slots["business_age_months"] == age
    assert slots["term_months"] == term
