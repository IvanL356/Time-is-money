"""Default local conversation never reaches a generative API or requires its key."""

import copy
from io import BytesIO
from unittest.mock import MagicMock

import pytest

from credit_intent import agent, chat, intake

COMPANY = {
    "legal_form": "ooo",
    "activity": "магазин",
    "annual_revenue": 24_000_000,
    "business_age_months": 36,
    "has_collateral": False,
}
TEXT = "Нужен 1 млн на закупку товара на 12 месяцев"


def request(text=TEXT, company=None):
    return {
        "messages": [{"role": "user", "content": text}],
        "context": {"company": company if company is not None else COMPANY},
    }


def model_result(*, uncertain=False):
    return {
        "intent": "working_capital",
        "title": "Оборотный кредит",
        "confidence": 0.98,
        "needs_clarification": uncertain,
        "product_hint": "Оборотные средства",
        "scores": {"working_capital": 0.98},
        "top2": [],
        "backend": "transformer",
        "slots": {},
        "missing_slots": [],
        "agent": None,
    }


@pytest.fixture(autouse=True)
def no_remote(monkeypatch):
    monkeypatch.delenv("CREDIT_DIALOGUE_BACKEND", raising=False)
    monkeypatch.delenv("CREDIT_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("CREDIT_AGENT_MODEL", raising=False)
    monkeypatch.delenv("CREDIT_CATALOG_URL", raising=False)

    def forbidden(*args, **kwargs):
        pytest.fail("default local mode must not call a remote language model")

    monkeypatch.setattr(agent, "consult", forbidden)
    monkeypatch.setattr(agent, "request_json", forbidden)
    monkeypatch.setattr(intake, "collect", forbidden)
    monkeypatch.setattr(intake, "request_json", forbidden)


def test_default_intro_uses_no_local_classifier_or_remote_llm():
    result = chat.start_chat({})
    assert result["assistant_backend"] == "local" and result["stage"] == "collecting"
    assert result["content"] and "goal" in result["missing_fields"]
    assert result["extracted"]["purpose"] is None


def test_partial_chat_never_constructs_classifier_or_queries_catalog(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("incomplete packet must not classify or query catalog")

    monkeypatch.setattr(chat, "retrieve_catalog", forbidden)
    result = chat.reply_to_chat(request("Привет", company={}), forbidden)
    assert result["assistant_backend"] == "local" and result["stage"] == "collecting"
    assert {"goal", "amount", "term_months"} <= set(result["missing_fields"])


def test_completed_local_collection_calls_model_once_then_reads_catalog(monkeypatch):
    events = []

    class Classifier:
        def predict_with_agent(self, text, consult=False):
            assert consult is False
            events.append("model")
            return model_result()

    def factory():
        events.append("load")
        return Classifier()

    def catalog(intent, slots, **kwargs):
        assert intent == "working_capital" and slots["amount"] == 1_000_000
        assert slots["term_months"] == 12 and slots["business_age_months"] == 36
        events.append("catalog")
        return {"status": "no_matches", "products": []}

    monkeypatch.setattr(chat, "retrieve_catalog", catalog)
    result = chat.reply_to_chat(request(), factory, include_prediction=True)
    assert events == ["load", "model", "catalog"]
    assert result["assistant_backend"] == "local" and result["stage"] == "ready"
    assert result["extracted"] == {
        "amount": 1_000_000,
        "term_months": 12,
        "purpose": "working_capital",
        "has_collateral": False,
    }
    assert result["catalog"]["status"] == "no_matches"
    assert result["prediction"]["agent"]["provider"] == "local_rules"
    assert result["prediction"]["agent"]["model"] is None


def test_uncertain_model_never_reads_catalog_and_asks_goal(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("uncertain purpose must not query catalog")

    class Classifier:
        def predict_with_agent(self, *args, **kwargs):
            return model_result(uncertain=True)

    monkeypatch.setattr(chat, "retrieve_catalog", forbidden)
    result = chat.reply_to_chat(request(), Classifier)
    assert result["stage"] == "collecting" and result["missing_fields"] == ["goal"]
    assert result["extracted"]["purpose"] is None
    assert result["catalog"]["status"] == "needs_clarification"
    assert "на что именно" in result["content"]


def test_strategy_uses_local_financial_context_without_loading_model():
    def forbidden():
        pytest.fail("strategy advice must not load intent model")

    payload = request("Выбираю стратегию роста")
    payload["context"]["strategy"] = "growth"
    payload["context"]["company"]["finances"] = [
        {"month": "2026-09-01", "revenue": 100000, "profit": -1000},
    ]
    result = chat.reply_to_chat(payload, forbidden)
    assert result["stage"] == "strategy" and result["assistant_backend"] == "local"
    assert "отрицательный" in result["content"]


def test_dynamic_backend_choice_requires_explicit_remote_setting(monkeypatch):
    assert chat.dialogue_backend() == "local"
    calls = []
    monkeypatch.setattr(
        intake, "collect", lambda *args: calls.append("remote") or {"status": "ok"}
    )
    monkeypatch.setenv("CREDIT_DIALOGUE_BACKEND", "remote")
    assert chat.collect([], {}, {}) == {"status": "ok"}
    assert calls == ["remote"]
    monkeypatch.setenv("CREDIT_DIALOGUE_BACKEND", "local")
    assert chat.dialogue_backend() == "local"


def test_invalid_backend_does_not_fall_back_to_a_network_model(monkeypatch):
    monkeypatch.setenv("CREDIT_DIALOGUE_BACKEND", "invalid")
    with pytest.raises(chat.ModelUnavailable, match="invalid_dialogue_backend"):
        chat.start_chat({})


def test_local_collector_failure_never_falls_back_to_remote(monkeypatch):
    from credit_intent import local_intake

    monkeypatch.setattr(
        local_intake, "collect", lambda *args: {"status": "unavailable"}
    )
    with pytest.raises(chat.ModelUnavailable):
        chat.start_chat({})


def test_real_frozen_classifier_local_chain_with_database_http_contract(monkeypatch):
    """Use shipped trained LinearSVC and the real catalog adapter, with only HTTP mocked."""
    import json

    from credit_intent.predict import DEFAULT_MODEL, CreditIntentClassifier

    if not DEFAULT_MODEL.exists():
        pytest.fail("shipped classifier artifact is missing")
    product = {
        "id": "45bc7723-9f52-4a03-9d43-a9076741b59d",
        "slug": "working-capital",
        "name": "Оборотные средства из тестовой БД",
        "product_type": "working_capital",
        "description": "Закупка товаров",
        "min_amount": 1000000,
        "max_amount": 15000000,
        "min_term_months": 3,
        "max_term_months": 36,
        "rate_from": 18.0,
        "rate_to": 24.0,
        "requires_collateral": False,
        "min_business_age_months": 12,
        "min_annual_revenue": 12000000,
        "legal_forms": ["ooo"],
        "purposes": ["working_capital"],
        "decision_days": 3,
    }
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value = BytesIO(
        json.dumps([product]).encode()
    )
    monkeypatch.setattr("credit_intent.catalog.build_opener", lambda *args: opener)
    monkeypatch.setenv("CREDIT_CATALOG_URL", "http://catalog.test")
    classifier = CreditIntentClassifier(DEFAULT_MODEL)
    original = copy.deepcopy(product)
    result = chat.reply_to_chat(request(), lambda: classifier, include_prediction=True)
    assert result["extracted"]["purpose"] == "working_capital"
    assert result["prediction"]["agent"]["referenced_product_ids"] == [product["id"]]
    assert product["name"] in result["content"]
    assert result["catalog"]["products"] == [original]
    assert opener.open.call_args.args[0].get_method() == "GET"
    assert opener.open.call_count == 1


def test_legacy_classifier_adviser_uses_local_default(monkeypatch):
    from credit_intent.predict import CreditIntentClassifier

    monkeypatch.delenv("CREDIT_DIALOGUE_BACKEND", raising=False)
    monkeypatch.setattr(
        "credit_intent.agent.consult", lambda *args: pytest.fail("remote model called")
    )
    classifier = object.__new__(CreditIntentClassifier)
    monkeypatch.setattr(
        classifier,
        "predict",
        lambda text: {
            "intent": "consultation",
            "needs_clarification": True,
        },
    )
    result = classifier.predict_with_agent("Подскажите кредит")
    assert result["agent"]["provider"] == "local_rules"
    assert result["agent"]["model"] is None
