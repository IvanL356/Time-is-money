"""The public conversation must not load a classifier before Gemini finishes intake."""

from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from credit_intent import app as api
from credit_intent import chat

FULL_SLOTS = {
    "amount": 1_500_000,
    "term_months": 12,
    "legal_form": "ooo",
    "industry": "Торговля",
    "annual_revenue": 24_000_000,
    "business_age_months": 36,
    "collateral": "none",
}
FULL_TEXT = (
    "Нужен кредит 1.5 млн на закупку товара на 12 месяцев. "
    "ООО, торговля, бизнесу 3 года, годовая выручка 24 млн, без залога."
)


def envelope(text="Привет, нужен кредит", *, request_id="intake-flow-1", context=None):
    return {
        "request_id": request_id,
        "task": "chat",
        "created_at": "2026-10-19T12:00:00Z",
        "payload": {
            "messages": [{"role": "user", "content": text}],
            "context": context or {},
        },
    }


def collected(stage="collecting", **changes):
    result = {
        "status": "ok",
        "stage": stage,
        "content": "Для какой задачи нужны деньги и о какой сумме идёт речь?",
        "goal": None,
        "slots": {},
        "missing_fields": [
            "goal",
            "amount",
            "term_months",
            "legal_form",
            "industry",
            "revenue",
            "business_age_months",
            "collateral",
        ],
        "unknown_fields": [],
        "model": "gemini-test",
        "error": None,
    }
    result.update(changes)
    return result


@pytest.fixture
def flow(monkeypatch, tmp_path):
    monkeypatch.delenv("CREDIT_AI_API_KEY", raising=False)
    calls = {"factory": 0, "predict": [], "catalog": [], "intake": [], "consult": []}
    state = {"ready": False, "intake": collected()}

    class Classifier:
        def predict_with_agent(self, text, consult=False):
            assert consult is False
            calls["predict"].append(text)
            return {
                "intent": "working_capital",
                "title": "Оборотные средства",
                "confidence": 0.99,
                "needs_clarification": False,
                "product_hint": "Оборотные средства",
                "scores": {"working_capital": 0.99},
                "top2": [],
                "backend": "transformer",
                "slots": {},
                "missing_slots": [],
                "agent": None,
            }

    def factory(*_):
        if not state["ready"]:
            pytest.fail("classifier was loaded before intake completed")
        calls["factory"] += 1
        return Classifier()

    def catalog(intent, slots, **_):
        if not state["ready"]:
            pytest.fail("catalog was queried before intake completed")
        calls["catalog"].append(copy.deepcopy(slots))
        return {"status": "ok", "products": []}

    def intake(*args, **kwargs):
        calls["intake"].append((copy.deepcopy(args), copy.deepcopy(kwargs)))
        return copy.deepcopy(state["intake"])

    def consult(text, result):
        calls["consult"].append(copy.deepcopy(result))
        return {
            "status": "ok",
            "question": "Подбор выполнен по сведениям о вашем бизнесе.",
            "followups": [],
            "suggested_intent": "working_capital",
            "reason": "",
            "provider": "openai_compatible",
            "model": "gemini-test",
            "referenced_product_ids": [],
            "error": None,
        }

    monkeypatch.setattr(api, "get_classifier", factory)
    monkeypatch.setattr(chat, "collect", intake)
    monkeypatch.setattr(chat, "retrieve_catalog", catalog)
    monkeypatch.setattr(api, "retrieve_catalog", catalog)
    monkeypatch.setattr(chat, "consult", consult)
    client = TestClient(
        api.create_app(
            chat_mode="intake",
            backend="transformer",
            exchange_path=tmp_path / "exchange.sqlite3",
        )
    )
    return client, state, calls


def test_incomplete_chat_asks_question_without_loading_model_or_catalog(flow):
    client, _, calls = flow
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["stage"] == "collecting"
    assert payload["content"]
    assert {"goal", "amount", "term_months"} <= set(payload["missing_fields"])
    assert len(calls["intake"]) == 1
    assert calls["factory"] == 0 and not calls["predict"] and not calls["catalog"]
    assert not calls["consult"]


def test_ready_packet_calls_trained_classifier_and_catalog_once(flow):
    client, state, calls = flow
    state["ready"] = True
    state["intake"] = collected(
        "ready",
        content="Данных достаточно.",
        goal="закупку товара",
        slots=FULL_SLOTS,
        missing_fields=[],
    )
    response = client.post("/chat", json=envelope(FULL_TEXT))
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["stage"] == "ready" and payload["missing_fields"] == []
    assert payload["extracted"] == {
        "amount": 1_500_000,
        "term_months": 12,
        "purpose": "working_capital",
    }
    assert calls["factory"] == len(calls["predict"]) == len(calls["catalog"]) == 1
    assert calls["catalog"][0]["business_age_months"] == 36
    assert calls["catalog"][0]["term_months"] == 12
    assert len(calls["consult"]) == 1


def test_strategy_is_remote_only_and_does_not_require_loan_details(flow):
    client, state, calls = flow
    state["intake"] = collected(
        "strategy",
        content="Для роста сравните нагрузку и денежный поток.",
        missing_fields=[],
    )
    response = client.post(
        "/chat",
        json=envelope(
            "Помоги выбрать стратегию развития", context={"strategy": "growth"}
        ),
    )
    assert response.status_code == 200
    assert response.json()["payload"]["stage"] == "strategy"
    assert calls["factory"] == 0 and not calls["catalog"] and not calls["consult"]


def test_partial_response_replay_does_not_recall_gemini_or_local_model(flow):
    client, _, calls = flow
    first = client.post("/chat", json=envelope())
    replay = envelope()
    replay["created_at"] = "2026-10-19T12:01:00Z"
    repeated = client.post("/chat", json=replay)
    assert repeated.status_code == 200 and repeated.json() == first.json()
    assert len(calls["intake"]) == 1 and calls["factory"] == 0


@pytest.mark.parametrize("consult", [None, True])
def test_predict_default_and_consult_true_also_collect_before_inference(flow, consult):
    client, _, calls = flow
    body = {"text": "Привет, нужен кредит"}
    if consult is not None:
        body["consult"] = consult
    response = client.post("/predict", json=body)
    assert response.status_code == 200
    assert response.json()["stage"] == "collecting"
    assert calls["factory"] == 0 and not calls["catalog"]
    assert len(calls["intake"]) == 1


def test_explicit_diagnostic_predict_bypasses_remote_intake(flow):
    client, state, calls = flow
    state["ready"] = True
    response = client.post(
        "/predict",
        json={"text": "закупка товара", "consult": False, "retrieve_products": False},
    )
    assert response.status_code == 200
    assert response.json()["intent"] == "working_capital"
    assert calls["factory"] == len(calls["predict"]) == 1
    assert not calls["intake"] and not calls["catalog"] and not calls["consult"]


def test_health_is_metadata_and_does_not_load_any_model(flow):
    client, _, calls = flow
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["classifier_loaded"] is False
    assert calls["factory"] == 0 and not calls["intake"] and not calls["catalog"]


def test_existing_company_context_reaches_intake_without_inventing_rating_or_age(flow):
    client, _, calls = flow
    company = {
        "legal_form": "ooo",
        "activity": "Торговля",
        "annual_revenue": 24_000_000,
    }
    response = client.post("/chat", json=envelope(context={"company": company}))
    assert response.status_code == 200
    assert calls["intake"]
    arguments = json.dumps(calls["intake"], ensure_ascii=False)
    assert "Торговля" in arguments and "24000000" in arguments
    business = response.json()["payload"]["business"]
    assert business.get("business_age_months") is None
    assert business.get("credit_rating") is None
    assert calls["factory"] == 0


def test_provider_lying_ready_is_rejected_before_classifier(flow, monkeypatch):
    from credit_intent import intake

    client, _, calls = flow
    fake = {
        "stage": "ready",
        "content": "Все данные собраны.",
        "goal": None,
        "slots": {},
        "missing_fields": [],
        "unknown_fields": [],
        "evidence": {},
    }
    monkeypatch.setattr(
        intake,
        "request_json",
        lambda *args, **kwargs: {
            "model": "gemini-test",
            "choices": [
                {"finish_reason": "stop", "message": {"content": json.dumps(fake)}}
            ],
        },
    )
    monkeypatch.setattr(chat, "collect", intake.collect)
    response = client.post("/chat", json=envelope())
    assert response.status_code == 502
    assert calls["factory"] == 0 and not calls["predict"] and not calls["catalog"]


def test_completed_predict_returns_actual_category_after_intake(flow):
    client, state, calls = flow
    state["ready"] = True
    state["intake"] = collected(
        "ready",
        content="Данных достаточно.",
        goal="закупку товара",
        slots=FULL_SLOTS,
        missing_fields=[],
    )
    response = client.post("/predict", json={"text": FULL_TEXT, "consult": True})
    assert response.status_code == 200
    body = response.json()
    assert body["stage"] == "ready" and body["intent"] == "working_capital"
    assert body["agent"]["model"] == "gemini-test"
    assert calls["factory"] == len(calls["predict"]) == len(calls["catalog"]) == 1


def test_followup_preserves_history_and_only_then_loads_model(flow):
    client, state, calls = flow
    original = envelope()
    first = client.post("/chat", json=original)
    assert first.status_code == 200 and calls["factory"] == 0
    state["ready"] = True
    state["intake"] = collected(
        "ready",
        content="Данных достаточно.",
        goal="закупку товара",
        slots=FULL_SLOTS,
        missing_fields=[],
    )
    followup = copy.deepcopy(original)
    followup["request_id"] = "intake-flow-2"
    followup["payload"]["messages"].extend(
        [
            {"role": "assistant", "content": first.json()["payload"]["content"]},
            {"role": "user", "content": FULL_TEXT},
        ]
    )
    second = client.post("/chat", json=followup)
    assert second.status_code == 200
    assert second.json()["payload"]["stage"] == "ready"
    dialogue = calls["intake"][1][0][0]
    assert dialogue == followup["payload"]["messages"]
    assert len(calls["intake"]) == 2 and calls["factory"] == len(calls["predict"]) == 1


def test_failed_intake_never_loads_model_and_same_id_can_retry(flow):
    client, state, calls = flow
    state["intake"] = collected(
        status="unavailable", content="", error={"code": "timeout"}
    )
    assert client.post("/chat", json=envelope()).status_code == 502
    assert calls["factory"] == 0 and not calls["catalog"]
    state["intake"] = collected()
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    assert response.json()["payload"]["stage"] == "collecting"
    assert len(calls["intake"]) == 2 and calls["factory"] == 0
