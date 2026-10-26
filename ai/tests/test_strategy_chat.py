"""New default: two backend-driven scenarios, safe replay and no legacy intake."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from credit_intent import app as api
from credit_intent import chat, strategy_chat, victor
from credit_intent.strategies import DATA_FIELD


@pytest.fixture
def snapshot():
    return json.loads(
        (Path(__file__).parent / "fixtures/strategy_limits_v1.json").read_text(
            encoding="utf-8"
        )
    )


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("CREDIT_AI_API_KEY", raising=False)
    monkeypatch.delenv("CREDIT_CHAT_MODE", raising=False)
    monkeypatch.setenv("CREDIT_LOCAL_LLM_ENABLED", "0")

    def forbidden(*args, **kwargs):
        pytest.fail("default strategy chat must not invoke classifier or manual intake")

    monkeypatch.setattr(api, "get_classifier", forbidden)
    monkeypatch.setattr(chat, "collect", forbidden)
    return TestClient(api.create_app(exchange_path=tmp_path / "exchanges.sqlite3"))


def envelope(context=None, text="Помоги выбрать стратегию", **extra):
    return {
        "request_id": str(uuid4()),
        "task": "chat",
        "created_at": "2026-10-24T10:00:00Z",
        "payload": {
            "messages": [{"role": "user", "content": text}],
            "context": context or {},
            **extra,
        },
    }


def test_default_intro_victor_and_no_loan_questionnaire(client):
    request = envelope()
    request["payload"] = {"context": {}}
    intro = client.post("/chat/start", json=request).json()["payload"]
    assert intro["assistant_name"] == "Виктор" and "Виктор" in intro["content"]
    assert intro["missing_fields"] == [] and "залог" not in intro["content"].lower()
    assert "сумм" not in intro["content"].lower()
    assert client.get("/health").json()["chat_mode"] == "strategies"


def test_default_recommendation_uses_only_three_backend_calculations(client, snapshot):
    result = client.post("/chat", json=envelope({"strategy_limits": snapshot})).json()[
        "payload"
    ]
    assert result["scenario"] == "recommendation" and result["stage"] == "ready"
    assert result["strategies"]["recommended"]["product_slug"] == "investment"
    assert result["strategies"]["transport_source"] == "backend_context"
    assert "залог" not in result["content"].lower() and "общий" in result["content"]
    assert "2 660 000 ₽" in result["content"] and "17,5%" in result["content"]
    assert result["extracted"] == {"amount": None, "term_months": None, "purpose": None}
    assert result["missing_fields"] == []


def test_calculator_scenario_compares_and_preserves_original_choice(client, snapshot):
    result = client.post(
        "/chat",
        json=envelope(
            {
                "strategy_limits": snapshot,
                "calculator": {
                    "product_slug": "express-loan",
                    "amount": 100000,
                    "term_months": 6,
                    "rate": 21.5,
                },
            }
        ),
    ).json()["payload"]
    assert result["scenario"] == "calculator"
    assert result["strategies"]["comparison"]["selected_product_slug"] == "express-loan"
    assert result["strategies"]["comparison"]["status"] == "alternative"
    assert result["strategies"]["recommended"]["product_slug"] == "investment"
    assert "Ваш вариант доступен" in result["content"]


def test_best_calculator_choice_is_confirmed_without_forced_switch(client, snapshot):
    result = client.post(
        "/chat", json=envelope({"strategy_limits": snapshot, "strategy": "growth"})
    ).json()["payload"]
    assert result["strategies"]["comparison"]["status"] == "best"
    assert "Причин советовать другой" in result["content"]


@pytest.mark.parametrize(
    "text", ["Кто ты?", "Привет!", "Какая завтра погода?", "Расскажи анекдот"]
)
def test_identity_and_off_topic_are_friendly_and_do_not_fetch(
    client, monkeypatch, text
):
    def forbidden(*a, **k):
        pytest.fail("general conversation must not fetch private credit calculations")

    monkeypatch.setattr(strategy_chat, "fetch_strategy_limits", forbidden)
    result = client.post("/chat", json=envelope(text=text)).json()["payload"]
    assert result["strategy_status"] == "conversation"
    assert not result.get("strategies") and result["missing_fields"] == []
    assert "Виктор" in result["content"] or "стратег" in result["content"]


def test_missing_company_does_not_ask_amount_term_or_collateral(client):
    result = client.post("/chat", json=envelope()).json()["payload"]
    assert result["strategy_status"] == "awaiting_company"
    assert not any(
        s in result["content"].lower() for s in ["какая сумма", "какой срок", "залог"]
    )


def test_need_data_round_and_denial_and_completed_snapshot(client, snapshot):
    body = envelope({"company": {"activity": "торговля"}}, available_data=[DATA_FIELD])
    assert client.post("/chat", json=body).json()["payload"] == {
        "need_data": [DATA_FIELD]
    }
    denied = envelope(
        {"company": {"activity": "торговля"}},
        available_data=[DATA_FIELD],
        denied=[DATA_FIELD],
    )
    result = client.post("/chat", json=denied).json()["payload"]
    assert "need_data" not in result and result["strategy_status"] == "denied"
    supplied = envelope(
        {"company": {"activity": "торговля"}},
        available_data=[DATA_FIELD],
        provided={DATA_FIELD: snapshot},
    )
    result = client.post("/chat", json=supplied).json()["payload"]
    assert result["strategies"]["transport_source"] == "backend_provided"
    assert result["strategies"]["recommended"]["product_slug"] == "investment"


def test_current_backend_missing_integration_is_explicit(client):
    result = client.post(
        "/chat",
        json=envelope(
            {"company": {"activity": "торговля"}},
            available_data=["company.applications"],
        ),
    ).json()["payload"]
    assert "need_data" not in result and "strategies" not in result
    assert result["strategy_status"] == "not_provided"
    assert "backend" in result["content"]


def test_authoritative_http_failure_never_uses_stale_snapshot(
    client, monkeypatch, snapshot
):
    monkeypatch.setenv("CREDIT_AI_API_KEY", "private-service-key")
    monkeypatch.setattr(
        strategy_chat,
        "fetch_strategy_limits",
        lambda *_: {"status": "unauthorized", "limits": None},
    )
    body = envelope(
        {"strategy_limits": snapshot}, company_id="4359a780-a28d-4d94-832f-3bbdb8991b3c"
    )
    assert client.post("/chat", json=body).status_code == 401
    result = client.post(
        "/chat", json=body, headers={"Authorization": "Bearer private-service-key"}
    ).json()["payload"]
    assert result["strategy_status"] == "unauthorized" and "strategies" not in result


def test_http_replay_and_changed_payload_conflict(client, snapshot):
    body = envelope({"strategy_limits": snapshot})
    first = client.post("/chat", json=body)
    assert first.json() == client.post("/chat", json=body).json()
    body["payload"]["context"]["strategy"] = "balance"
    assert client.post("/chat", json=body).status_code == 409


def test_invalid_provided_snapshot_not_turned_into_offers(client):
    result = client.post(
        "/chat", json=envelope(provided={DATA_FIELD: {"products": []}})
    ).json()["payload"]
    assert result["strategy_status"] == "invalid_data" and "strategies" not in result


def test_actual_model_words_are_kept_but_cannot_supply_numbers(
    client, monkeypatch, snapshot
):
    monkeypatch.setenv("CREDIT_LOCAL_LLM_ENABLED", "1")
    monkeypatch.setattr(
        victor.local_language,
        "_request_messages",
        lambda _: "Давайте спокойно сравним варианты.",
    )
    result = client.post("/chat", json=envelope({"strategy_limits": snapshot})).json()[
        "payload"
    ]
    assert result["content"].startswith("Давайте спокойно сравним варианты.")
    assert result["question_backend"].startswith("qwen")
    monkeypatch.setattr(
        victor.local_language,
        "_request_messages",
        lambda _: "Банк одобрил 1000000 под 1%.",
    )
    result = client.post("/chat", json=envelope({"strategy_limits": snapshot})).json()[
        "payload"
    ]
    assert result["question_backend"] == "deterministic"
    assert result["question_error"]["code"] == "unsafe_guidance"
    assert "одобрил 1000000" not in result["content"]


def test_missing_six_months_does_not_reopen_manual_intake(client, snapshot):
    snapshot["months"] = 2
    for p in snapshot["products"]:
        p.update(available=False, limit=None, monthly_payment=None)
        p["checks"].append(
            {
                "code": "months",
                "title": "Нужны показатели за шесть месяцев",
                "status": "failed",
            }
        )
    result = client.post("/chat", json=envelope({"strategy_limits": snapshot})).json()[
        "payload"
    ]
    assert result["strategies"]["recommended"] is None
    assert result["missing_fields"] == []
    assert "показатели" in result["content"] and "залог" not in result["content"]


def test_existing_frontend_calculator_text_is_a_hypothesis_not_intake(client, snapshot):
    text = "Рассчитал кредит: 1\u00a0500\u00a0000 ₽ на 24 месяца под 18,5%, платёж 75\u00a0000 ₽. Что скажешь?"
    result = client.post(
        "/chat", json=envelope({"strategy_limits": snapshot}, text=text)
    ).json()["payload"]
    assert result["scenario"] == "calculator"
    comparison = result["strategies"]["comparison"]
    assert (
        comparison["status"] == "custom" and comparison["selected_product_slug"] is None
    )
    assert comparison["benchmark_product_slug"] == "investment"
    assert comparison["calculator"] == {
        "amount": 1500000,
        "term_months": 24,
        "rate": 18.5,
        "monthly_payment": 75000,
    }
    assert result["extracted"]["amount"] is None
    assert result["strategies"]["recommended"]["rate"] == 17.5
    assert "Ваш сценарий из калькулятора" in result["content"]


def test_plain_manual_loan_text_does_not_start_old_questionnaire(client):
    result = client.post(
        "/chat", json=envelope(text="Нужен кредит 3000000 на 10 лет")
    ).json()["payload"]
    assert result["strategy_status"] == "awaiting_company"
    assert result["missing_fields"] == [] and result["extracted"]["amount"] is None


@pytest.mark.parametrize(
    "bad",
    [
        "Давайте обсуждать стратегию более серьезно.",
        "Я сравню с моими рассчитанными условиями кредита.",
    ],
)
def test_victor_does_not_scold_or_claim_backend_calculations(client, monkeypatch, bad):
    monkeypatch.setenv("CREDIT_LOCAL_LLM_ENABLED", "1")
    monkeypatch.setattr(victor.local_language, "_request_messages", lambda _: bad)
    result = client.post("/chat", json=envelope(text="Расскажи анекдот")).json()[
        "payload"
    ]
    assert result["question_backend"] == "deterministic"
    assert bad not in result["content"]
    assert result["question_error"]["code"] == "unsafe_guidance"


def test_denied_data_cannot_be_reintroduced_as_a_stale_snapshot(client, snapshot):
    body = envelope(
        {"strategy_limits": snapshot},
        provided={DATA_FIELD: snapshot},
        denied=[DATA_FIELD],
    )
    result = client.post("/chat", json=body).json()["payload"]
    assert result["strategy_status"] == "denied" and "strategies" not in result


def test_invalid_fresh_provided_data_never_falls_back_to_old_context(client, snapshot):
    body = envelope(
        {"strategy_limits": snapshot}, provided={DATA_FIELD: {"products": []}}
    )
    result = client.post("/chat", json=body).json()["payload"]
    assert result["strategy_status"] == "invalid_data" and "strategies" not in result


def test_model_cannot_reintroduce_manual_intake(client, monkeypatch):
    monkeypatch.setenv("CREDIT_LOCAL_LLM_ENABLED", "1")
    monkeypatch.setattr(
        victor.local_language,
        "_request_messages",
        lambda _: "Какая сумма кредита вам нужна и на какой срок?",
    )
    result = client.post("/chat", json=envelope()).json()["payload"]
    assert result["question_backend"] == "deterministic"
    assert "Выберите компанию" in result["content"]
    assert "Какая сумма" not in result["content"]


def test_short_confirmation_with_snapshot_returns_comparison(client, snapshot):
    result = client.post(
        "/chat", json=envelope({"strategy_limits": snapshot}, text="Да")
    ).json()["payload"]
    assert (
        result["scenario"] == "recommendation" and result["strategies"]["recommended"]
    )


def test_off_topic_model_response_must_actually_return_to_strategy(client, monkeypatch):
    monkeypatch.setenv("CREDIT_LOCAL_LLM_ENABLED", "1")
    joke = "Вот анекдот про кредитного специалиста: он всегда ходит в форме."
    monkeypatch.setattr(victor.local_language, "_request_messages", lambda _: joke)
    result = client.post("/chat", json=envelope(text="Расскажи анекдот")).json()[
        "payload"
    ]
    assert result["question_backend"] == "deterministic"
    assert result["question_error"]["code"] == "unsafe_guidance"
    assert "стратег" in result["content"] and joke not in result["content"]
