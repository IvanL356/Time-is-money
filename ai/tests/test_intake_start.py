"""A real Gemini collection call greets the user before any loan-model work."""

from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from credit_intent import app as api
from credit_intent import chat, intake
from credit_intent.agent import ProviderError

MISSING = [
    "goal",
    "amount",
    "term_months",
    "legal_form",
    "industry",
    "revenue",
    "business_age_months",
    "collateral",
]
CHECKLIST = (
    "Расскажите, на что нужен кредит, какая сумма и срок вам подходят, какая форма бизнеса, "
    "чем вы занимаетесь, какая выручка за месяц или год, сколько лет работает компания и есть ли залог. "
    "Можно ответить на всё сразу."
)


def start_request(*, context=None, request_id="start-test-1"):
    return {
        "request_id": request_id,
        "task": "chat",
        "created_at": "2026-10-19T12:00:00Z",
        "payload": {"context": context or {}},
    }


def document(**changes):
    result = {
        "stage": "collecting",
        "content": CHECKLIST,
        "goal": None,
        "slots": {},
        "missing_fields": MISSING.copy(),
        "unknown_fields": [],
        "evidence": {},
    }
    result.update(changes)
    return result


@pytest.fixture
def start(monkeypatch, tmp_path):
    monkeypatch.setenv("CREDIT_DIALOGUE_BACKEND", "remote")
    monkeypatch.delenv("CREDIT_AI_API_KEY", raising=False)
    calls = []
    state = {"reply": document(), "error": None}

    def provider(messages, **options):
        calls.append((copy.deepcopy(messages), options.copy()))
        if state["error"]:
            raise ProviderError(state["error"])
        return {
            "model": "gemini-test",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(state["reply"], ensure_ascii=False),
                    },
                },
            ],
        }

    def forbidden(*args, **kwargs):
        pytest.fail(
            "starting or incomplete conversation must not invoke classifier/catalog"
        )

    monkeypatch.setattr(intake, "request_json", provider)
    monkeypatch.setattr(api, "get_classifier", forbidden)
    monkeypatch.setattr(api, "retrieve_catalog", forbidden)
    monkeypatch.setattr(chat, "retrieve_catalog", forbidden)
    app = api.create_app(
        chat_mode="intake",
        backend="transformer",
        exchange_path=tmp_path / "exchange.sqlite3",
    )
    return TestClient(app), state, calls, tmp_path


def test_start_calls_gemini_with_empty_dialogue_and_returns_full_checklist(start):
    client, _, calls, _ = start
    response = client.post("/chat/start", json=start_request())
    assert response.status_code == 200
    body = response.json()
    assert body["request_id"] == "start-test-1" and body["status"] == "ok"
    payload = body["payload"]
    assert payload["stage"] == "collecting"
    assert payload["content"] == CHECKLIST
    assert set(payload["missing_fields"]) == set(MISSING)
    assert payload["extracted"] == {
        "amount": None,
        "term_months": None,
        "purpose": None,
    }
    assert "credit_rating" not in payload["missing_fields"]
    assert len(calls) == 1
    sent = json.loads(calls[0][0][1]["content"])
    assert sent["dialogue"] == [] and sent["known_slots"] == {}
    assert client.get("/health").json()["classifier_loaded"] is False


def test_start_replay_survives_app_restart_without_second_gemini_call(start):
    client, _, calls, tmp_path = start
    first = client.post("/chat/start", json=start_request())
    assert first.status_code == 200
    repeated = start_request()
    repeated["created_at"] = "2026-10-19T12:01:00Z"
    assert client.post("/chat/start", json=repeated).json() == first.json()
    restarted = TestClient(
        api.create_app(
            chat_mode="intake",
            backend="transformer",
            exchange_path=tmp_path / "exchange.sqlite3",
        )
    )
    assert restarted.post("/chat/start", json=repeated).json() == first.json()
    assert len(calls) == 1


def test_service_key_protects_initial_message_before_gemini(start, monkeypatch):
    client, _, calls, _ = start
    monkeypatch.setenv("CREDIT_AI_API_KEY", "test-start-service-key")
    assert client.post("/chat/start", json=start_request()).status_code == 401
    assert not calls
    response = client.post(
        "/chat/start",
        json=start_request(),
        headers={"Authorization": "Bearer test-start-service-key"},
    )
    assert response.status_code == 200 and len(calls) == 1
    assert "test-start-service-key" not in response.text
    assert "test-start-service-key" not in json.dumps(calls, ensure_ascii=False)


def test_initial_provider_failure_is_explicit_and_retryable(start):
    client, state, calls, _ = start
    state["error"] = "timeout"
    response = client.post("/chat/start", json=start_request())
    assert response.status_code == 502
    assert len(calls) == 1  # Transport failures do not trigger JSON repair.
    state["error"] = None
    response = client.post("/chat/start", json=start_request())
    assert (
        response.status_code == 200
        and response.json()["payload"]["content"] == CHECKLIST
    )
    assert len(calls) == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"messages": []},
        {"messages": [{"role": "user", "content": "Подбери кредит"}]},
        {"context": {"company": {"legal_form": "invented"}}},
        {"unexpected": True},
    ],
)
def test_start_rejects_malformed_payload_without_calling_gemini(start, payload):
    client, _, calls, _ = start
    request = start_request()
    request["payload"] = payload
    assert client.post("/chat/start", json=request).status_code == 422
    assert not calls


def test_start_rejects_provider_claiming_ready_without_any_user_data(start):
    client, state, calls, _ = start
    state["reply"] = document(stage="ready", content="Всё готово.", missing_fields=[])
    response = client.post("/chat/start", json=start_request())
    assert response.status_code == 502
    assert len(calls) == 2  # One bounded validation repair, then fail closed.
    assert client.get("/health").json()["classifier_loaded"] is False


def test_known_company_fields_are_passed_and_not_requested_again(start):
    client, state, calls, _ = start
    company = {
        "legal_form": "ooo",
        "activity": "Торговля",
        "annual_revenue": 24_000_000,
        "business_age_months": 36,
        "has_collateral": False,
    }
    state["reply"] = document(
        content="Расскажите, на что нужен кредит, какая сумма и срок вам подходят. Можно ответить на всё сразу.",
        missing_fields=["goal", "amount", "term_months"],
    )
    response = client.post(
        "/chat/start", json=start_request(context={"company": company})
    )
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["missing_fields"] == ["goal", "amount", "term_months"]
    assert payload["business"]["business_age_months"] == 36
    assert payload["business"]["credit_rating"] is None
    sent = json.loads(calls[0][0][1]["content"])
    assert sent["known_slots"] == {
        "legal_form": "ooo",
        "industry": "Торговля",
        "annual_revenue": 24_000_000,
        "business_age_months": 36,
        "collateral": "none",
    }


def test_partial_answer_keeps_start_history_and_asks_only_remaining_fields(start):
    client, state, calls, _ = start
    greeting = client.post("/chat/start", json=start_request())
    assert greeting.status_code == 200
    partial = "Нужен 1 млн на закупку товара"
    state["reply"] = document(
        content="На какой срок нужен кредит?",
        goal="закупку товара",
        slots={"amount": 1_000_000},
        missing_fields=[
            "term_months",
            "legal_form",
            "industry",
            "revenue",
            "business_age_months",
            "collateral",
        ],
        evidence={"goal": partial, "amount": partial},
    )
    followup = start_request(request_id="start-test-2")
    followup["payload"]["messages"] = [
        {"role": "assistant", "content": greeting.json()["payload"]["content"]},
        {"role": "user", "content": partial},
    ]
    response = client.post("/chat", json=followup)
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["extracted"]["amount"] == 1_000_000
    assert (
        "goal" not in payload["missing_fields"]
        and "amount" not in payload["missing_fields"]
    )
    assert payload["content"] == state["reply"]["content"]
    sent = json.loads(calls[1][0][1]["content"])
    assert sent["dialogue"] == followup["payload"]["messages"]
    assert client.get("/health").json()["classifier_loaded"] is False


def test_existing_chat_still_requires_user_message(start):
    client, _, calls, _ = start
    request = start_request()
    request["payload"] = {"messages": [], "context": {}}
    assert client.post("/chat", json=request).status_code == 422
    request["payload"]["messages"] = [{"role": "assistant", "content": CHECKLIST}]
    assert client.post("/chat", json=request).status_code == 422
    assert not calls


def test_start_id_cannot_be_reused_for_another_chat_payload(start):
    client, _, calls, _ = start
    assert client.post("/chat/start", json=start_request()).status_code == 200
    request = start_request()
    request["payload"]["messages"] = [{"role": "user", "content": "Подбери кредит"}]
    assert client.post("/chat", json=request).status_code == 409
    assert len(calls) == 1
