"""HTTP compatibility with the current backend and explicit profile provenance."""

import copy

import pytest
from fastapi.testclient import TestClient

import credit_intent.app as api
from credit_intent import chat


def envelope(request_id="request-1", **overrides):
    result = {
        "request_id": request_id,
        "task": "chat",
        "created_at": "2026-10-19T09:00:00Z",
        "payload": {
            "messages": [
                {"role": "user", "content": "Нужно 1.5 млн на закупку товара"},
                {"role": "assistant", "content": "На какой срок?"},
                {"role": "user", "content": "На год"},
            ],
            "context": {
                "user_name": "Предприниматель",
                "strategy": None,
                "company": {
                    "name": "Магазин",
                    "legal_form": "ooo",
                    "activity": "Торговля",
                    "annual_revenue": 24_000_000,
                    "finances": [
                        {
                            "month": "2026-09-01",
                            "revenue": 2_000_000,
                            "profit": -10_000,
                            "pmkm": None,
                        },
                    ],
                    "recommended_strategy": None,
                },
            },
        },
    }
    result.update(overrides)
    return result


@pytest.fixture
def integration(monkeypatch, tmp_path):
    monkeypatch.delenv("CREDIT_AI_API_KEY", raising=False)
    calls = {"classify": [], "catalog": [], "consult": [], "collect": [], "load": []}

    class Classifier:
        def predict_with_agent(self, text, consult=False):
            assert consult is False
            calls["classify"].append(text)
            from credit_intent.slots import extract_slots

            return {
                "intent": "working_capital",
                "title": "Оборотные средства",
                "confidence": 0.98,
                "needs_clarification": False,
                "product_hint": "Оборотные средства",
                "scores": {"working_capital": 0.98},
                "top2": [],
                "backend": "transformer",
                "agent": None,
                **extract_slots(text),
            }

    def catalog(intent, slots, **kwargs):
        calls["catalog"].append(copy.deepcopy(slots))
        return {"status": "ok", "products": []}

    def consult(text, result):
        calls["consult"].append(copy.deepcopy(result))
        return {"status": "ok", "question": "Какой залог готовы предоставить?"}

    def collect(dialogue, known_slots, context):
        calls["collect"].append(
            {
                "dialogue": copy.deepcopy(dialogue),
                "slots": copy.deepcopy(known_slots),
                "context": copy.deepcopy(context),
            }
        )
        user = [message["content"] for message in dialogue if message["role"] == "user"]
        goal = next(
            (text for text in reversed(user) if "купить помещение" in text), user[0]
        )
        from credit_intent.slots import extract_profile_slots, extract_slots

        slots = {}
        for text in user:
            slots.update(
                {
                    key: value
                    for key, value in extract_slots(text)["slots"].items()
                    if value is not None
                }
            )
            slots.update(extract_profile_slots(text))
        slots.update(known_slots)
        stage = "strategy" if context.get("strategy") else "ready"
        return {
            "status": "ok",
            "stage": stage,
            "content": "Совет по стратегии",
            "goal": goal,
            "slots": slots,
            "missing_fields": [],
            "unknown_fields": [],
            "model": "gemini-test",
            "error": None,
        }

    def load(*args):
        calls["load"].append(True)
        return Classifier()

    monkeypatch.setattr(chat, "collect", collect)
    monkeypatch.setattr(api, "get_classifier", load)
    monkeypatch.setattr(chat, "retrieve_catalog", catalog)
    monkeypatch.setattr(api, "retrieve_catalog", catalog)
    monkeypatch.setattr(chat, "consult", consult)
    app = api.create_app(
        chat_mode="intake",
        backend="transformer",
        exchange_path=tmp_path / "exchange.sqlite3",
    )
    return TestClient(app), calls


def test_current_backend_envelope_preserves_followup_and_trusted_company(integration):
    client, calls = integration
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    body = response.json()
    assert body["request_id"] == "request-1" and body["status"] == "ok"
    assert body["payload"]["extracted"] == {
        "amount": 1_500_000,
        "term_months": 12,
        "purpose": "working_capital",
    }
    business = body["payload"]["business"]
    assert business["industry"] == "Торговля"
    assert business["annual_revenue"] == 24_000_000
    assert business["business_age_months"] is None and business["credit_rating"] is None
    assert len(calls["classify"]) == 1
    assert "Цель кредита: Нужно 1.5 млн на закупку товара" in calls["classify"][0]
    assert '"amount": 1500000' in calls["classify"][0]
    assert '"term_months": 12' in calls["classify"][0]
    assert calls["consult"][0]["context"]["company"]["finances"][0]["profit"] == -10_000
    assert "user_name" not in calls["consult"][0]["context"]


def test_request_id_replay_is_durable_and_does_not_call_gemini_twice(
    integration, monkeypatch, tmp_path
):
    client, calls = integration
    first = client.post("/chat", json=envelope()).json()
    repeated = envelope(created_at="2026-10-19T09:01:00Z")
    assert client.post("/chat", json=repeated).json() == first
    assert len(calls["consult"]) == 1
    # A new app instance opens the same durable exchange store.
    restarted = TestClient(
        api.create_app(
            chat_mode="intake",
            backend="transformer",
            exchange_path=tmp_path / "exchange.sqlite3",
        )
    )
    assert restarted.post("/chat", json=repeated).json() == first
    assert len(calls["consult"]) == 1
    repeated["payload"]["messages"][-1]["content"] = "На два года"
    assert client.post("/chat", json=repeated).status_code == 409
    assert len(calls["consult"]) == 1


def test_transient_consultant_failure_can_retry_same_request(integration, monkeypatch):
    client, calls = integration
    original = chat.consult
    monkeypatch.setattr(
        chat,
        "consult",
        lambda *_: {"status": "unavailable", "error": {"code": "timeout"}},
    )
    assert client.post("/chat", json=envelope()).status_code == 502
    monkeypatch.setattr(chat, "consult", original)
    assert client.post("/chat", json=envelope()).json()["status"] == "ok"
    assert len(calls["consult"]) == 1


def test_service_key_guards_prediction_and_backend_transport(integration, monkeypatch):
    client, calls = integration
    monkeypatch.setenv("CREDIT_AI_API_KEY", "private-service-test-key")
    assert client.post("/chat", json=envelope()).status_code == 401
    assert client.post("/predict", json={"text": "Нужен кредит"}).status_code == 401
    assert not calls["classify"]
    response = client.post(
        "/chat",
        json=envelope(),
        headers={"Authorization": "Bearer private-service-test-key"},
    )
    assert response.status_code == 200
    assert "private-service-test-key" not in response.text


def test_backend_profile_is_authorized_and_used_for_catalog(integration, monkeypatch):
    client, calls = integration
    company_id = "a608ec8c-f30f-44ef-847d-2c16289bceae"
    request = {
        "text": "Нужен кредит 1.5 млн на закупку на год",
        "company_id": company_id,
        "consult": False,
    }
    profile_calls = []

    def profile(value):
        profile_calls.append(value)
        return {
            "status": "ok",
            "company": {
                "legal_form": "ooo",
                "business_age_months": 60,
                "credit_rating": "A",
                "annual_revenue": 24_000_000,
                "activity": "Торговля",
            },
            "missing_fields": [],
        }

    monkeypatch.setattr(api, "fetch_profile", profile)
    assert client.post("/predict", json=request).status_code == 503
    assert not profile_calls
    monkeypatch.setenv("CREDIT_AI_API_KEY", "private-service-test-key")
    response = client.post(
        "/predict",
        json=request,
        headers={"Authorization": "Bearer private-service-test-key"},
    )
    assert response.status_code == 200
    slots = response.json()["slots"]
    assert slots["term_months"] == 12 and slots["business_age_months"] == 60
    assert slots["credit_rating"] == "A" and slots["legal_form"] == "ooo"
    assert calls["catalog"][-1]["business_age_months"] == 60
    assert profile_calls == [company_id]


def test_explicit_fields_override_text_without_becoming_loan_duration(integration):
    client, calls = integration
    result = client.post(
        "/predict",
        json={
            "text": "Бизнесу 5 лет, нужен кредит на закупку товара",
            "consult": False,
            "slots": {
                "amount": 2_000_000,
                "business_age_months": 60,
                "credit_rating": "B",
            },
        },
    )
    assert result.status_code == 200
    assert result.json()["slots"]["term_months"] is None
    assert calls["catalog"][-1]["business_age_months"] == 60
    assert (
        client.post(
            "/predict", json={"text": "кредит", "slots": {"term_months": 0}}
        ).status_code
        == 422
    )


def test_strategy_context_is_delivered_without_changing_backend_contract(integration):
    client, calls = integration
    request = envelope()
    request["payload"]["context"]["strategy"] = "profitability"
    request["payload"]["context"]["company"]["recommended_strategy"] = "balance"
    request["payload"]["messages"] = [
        {"role": "user", "content": "Выбираю стратегию «Выйти в плюс»"}
    ]
    assert client.post("/chat", json=request).status_code == 200
    assert not calls["load"] and not calls["classify"] and not calls["catalog"]
    assert not calls["consult"]
    context = calls["collect"][0]["context"]
    assert context["strategy"] == "profitability"
    assert context["company"]["recommended_strategy"] == "balance"


def test_invalid_contract_and_unsupported_score_are_explicit(integration):
    client, calls = integration
    request = envelope()
    request["payload"]["messages"] = []
    assert client.post("/chat", json=request).status_code == 422
    request["payload"]["messages"] = [
        {"role": "assistant", "content": "Уточните задачу"}
    ]
    assert client.post("/chat", json=request).status_code == 422
    response = client.post("/score", json=envelope(task="score", payload={}))
    assert response.status_code == 200
    assert response.json()["status"] == "error"
    assert response.json()["error"] == "scoring_model_not_configured"
    assert not calls["consult"]


def test_new_real_estate_goal_replaces_old_inventory_goal(integration):
    client, calls = integration
    request = envelope()
    request["payload"]["messages"].append(
        {"role": "user", "content": "Теперь хочу купить помещение под офис"}
    )
    assert client.post("/chat", json=request).status_code == 200
    assert len(calls["classify"]) == 1
    assert "Цель кредита: Теперь хочу купить помещение под офис" in calls["classify"][0]


@pytest.mark.parametrize(
    "clarification", ["ООО открыто 3 года назад", "Автосервис", "Оборот 1 млн в месяц"]
)
def test_business_clarification_does_not_replace_loan_goal(integration, clarification):
    client, calls = integration
    request = envelope()
    request["payload"]["messages"].append({"role": "user", "content": clarification})
    assert client.post("/chat", json=request).status_code == 200
    assert len(calls["classify"]) == 1
    assert "Цель кредита: Нужно 1.5 млн на закупку товара" in calls["classify"][0]
    assert '"amount": 1500000' in calls["classify"][0]
    assert '"term_months": 12' in calls["classify"][0]


def test_collecting_reply_never_loads_local_model_or_reads_catalog(
    integration, monkeypatch
):
    client, calls = integration

    def collecting(dialogue, known_slots, context):
        assert "amount" not in known_slots
        assert known_slots["annual_revenue"] == 24000000
        return {
            "status": "ok",
            "stage": "collecting",
            "content": "Как давно работает бизнес?",
            "goal": "закупку товара",
            "slots": {**known_slots, "amount": 1500000, "term_months": 12},
            "missing_fields": ["business_age_months", "collateral"],
            "unknown_fields": [],
        }

    monkeypatch.setattr(chat, "collect", collecting)
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    result = response.json()["payload"]
    assert result["stage"] == "collecting"
    assert result["missing_fields"] == ["business_age_months", "collateral"]
    assert result["extracted"] == {
        "amount": 1500000,
        "term_months": 12,
        "purpose": None,
    }
    assert result["business"]["business_age_months"] is None
    assert not calls["load"] and not calls["classify"]
    assert not calls["catalog"] and not calls["consult"]


def test_intake_failure_never_loads_local_model(integration, monkeypatch):
    client, calls = integration
    monkeypatch.setattr(chat, "collect", lambda *_: {"status": "unavailable"})
    response = client.post("/chat", json=envelope())
    assert response.status_code == 502
    assert not calls["load"] and not calls["classify"]
    assert not calls["catalog"] and not calls["consult"]


def test_factory_and_inference_happen_only_after_intake_is_ready(
    integration, monkeypatch
):
    client, calls = integration
    original_collect = chat.collect

    def ready(*args):
        assert not calls["load"] and not calls["classify"] and not calls["catalog"]
        return original_collect(*args)

    monkeypatch.setattr(chat, "collect", ready)
    result = client.post("/chat", json=envelope())
    assert result.status_code == 200
    assert result.json()["payload"]["stage"] == "ready"
    assert calls["load"] == [True]
    assert len(calls["classify"]) == len(calls["catalog"]) == len(calls["consult"]) == 1


def test_complete_application_uses_agent_goal_and_slots_not_latest_short_answer(
    integration,
):
    client, calls = integration
    request = envelope()
    request["payload"]["messages"].extend(
        [
            {"role": "assistant", "content": "Как давно работает бизнес?"},
            {"role": "user", "content": "ООО открыто 3 года назад"},
        ]
    )
    response = client.post("/chat", json=request)
    assert response.status_code == 200
    packet = calls["classify"][0]
    assert packet.startswith("Цель кредита: Нужно 1.5 млн на закупку товара")
    assert '"business_age_months": 36' in packet
    assert '"amount": 1500000' in packet and '"term_months": 12' in packet
    assert '"industry": "Торговля"' in packet


def test_pending_internal_prediction_is_none_and_ready_prediction_contains_result(
    integration, monkeypatch
):
    _, _calls = integration
    request = envelope()["payload"]

    def no_load():
        raise AssertionError("pending application must not load a model")

    original = chat.collect
    monkeypatch.setattr(
        chat,
        "collect",
        lambda *args: {
            "status": "ok",
            "stage": "collecting",
            "content": "Укажите стаж бизнеса",
            "slots": args[1],
            "goal": "закупку товара",
            "missing_fields": ["business_age_months"],
        },
    )
    pending = chat.reply_to_chat(request, no_load, include_prediction=True)
    assert pending["prediction"] is None
    monkeypatch.setattr(chat, "collect", original)
    ready = chat.reply_to_chat(
        request, lambda: api.get_classifier(), include_prediction=True
    )
    assert ready["prediction"]["intent"] == "working_capital"
    assert ready["prediction"]["agent"]["status"] == "ok"
    assert ready["prediction"]["catalog"]["status"] == "ok"


def test_trusted_company_beats_agent_or_dialogue_profile_changes(
    integration, monkeypatch
):
    client, calls = integration
    original = chat.collect

    def changed(*args):
        result = original(*args)
        result["slots"] = {**result["slots"], "annual_revenue": 1, "legal_form": "ip"}
        return result

    monkeypatch.setattr(chat, "collect", changed)
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    assert calls["catalog"][0]["annual_revenue"] == 24000000
    assert calls["catalog"][0]["legal_form"] == "ooo"


def test_explicitly_unknown_fields_are_not_requested_again_after_classification(
    integration, monkeypatch
):
    client, calls = integration
    original = chat.collect

    def ready_unknown(*args):
        result = original(*args)
        result["unknown_fields"] = ["business_age_months", "collateral"]
        return result

    monkeypatch.setattr(chat, "collect", ready_unknown)
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    assert "business_age_months" not in calls["consult"][0]["missing_slots"]
    assert "collateral" not in calls["consult"][0]["missing_slots"]


def test_agent_can_apply_later_correction_without_old_dialogue_being_pinned(
    integration, monkeypatch
):
    client, calls = integration
    original = chat.collect

    def corrected(dialogue, known_slots, context):
        assert "amount" not in known_slots and "term_months" not in known_slots
        result = original(dialogue, known_slots, context)
        result["slots"].update(amount=2000000, term_months=36)
        return result

    monkeypatch.setattr(chat, "collect", corrected)
    request = envelope()
    request["payload"]["messages"].append(
        {"role": "user", "content": "Нет, сумма два миллиона, срок три года"}
    )
    response = client.post("/chat", json=request)
    assert response.status_code == 200
    fields = response.json()["payload"]["extracted"]
    assert fields["amount"] == 2000000 and fields["term_months"] == 36
    assert calls["catalog"][0]["amount"] == 2000000
    assert calls["catalog"][0]["term_months"] == 36


def test_local_slot_guesses_cannot_fill_explicitly_unknown_business_fields(
    integration, monkeypatch
):
    client, calls = integration

    class GuessingClassifier:
        def predict_with_agent(self, packet, consult=False):
            assert consult is False
            return {
                "intent": "working_capital",
                "needs_clarification": False,
                "slots": {"business_age_months": 99, "credit_rating": "A"},
            }

    monkeypatch.setattr(api, "get_classifier", lambda *args: GuessingClassifier())
    response = client.post("/chat", json=envelope())
    assert response.status_code == 200
    result = response.json()["payload"]
    assert result["business"]["business_age_months"] is None
    assert result["business"]["credit_rating"] is None
    assert "business_age_months" not in calls["catalog"][0]
    assert "credit_rating" not in calls["catalog"][0]


def test_ready_prediction_can_explicitly_skip_catalog(integration):
    _, calls = integration
    result = chat.reply_to_chat(
        envelope()["payload"],
        lambda: api.get_classifier(),
        include_prediction=True,
        retrieve_products=False,
    )
    assert result["stage"] == "ready"
    assert result["prediction"]["catalog"] is None
    assert not calls["catalog"]
    assert len(calls["classify"]) == len(calls["consult"]) == 1
