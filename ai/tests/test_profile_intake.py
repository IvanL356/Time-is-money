"""Backend identity is resolved before Gemini and is never taken from user prose."""

from __future__ import annotations

import copy

import pytest
from fastapi.testclient import TestClient

from credit_intent import app as api
from credit_intent import chat

COMPANY_ID = "a608ec8c-f30f-44ef-847d-2c16289bceae"
HEADERS = {"Authorization": "Bearer profile-intake-test-key"}
FIELDS = [
    "goal",
    "amount",
    "term_months",
    "legal_form",
    "industry",
    "revenue",
    "business_age_months",
    "collateral",
]
COMPANY = {
    "name": "Магазин",
    "legal_form": "ooo",
    "activity": "Торговля",
    "annual_revenue": 24_000_000,
    "business_age_months": 36,
    "has_collateral": False,
}


def envelope(path, *, company_id=COMPANY_ID, context=None):
    payload = {"context": context or {}}
    if company_id is not None:
        payload["company_id"] = company_id
    if path == "/chat":
        payload["messages"] = [{"role": "user", "content": "Здравствуйте"}]
    return {
        "request_id": "profile-intake-1",
        "task": "chat",
        "created_at": "2026-10-19T12:00:00Z",
        "payload": payload,
    }


@pytest.fixture
def profile_flow(monkeypatch, tmp_path):
    monkeypatch.setenv("CREDIT_AI_API_KEY", "profile-intake-test-key")
    calls = {"events": [], "profile": [], "collect": []}
    state = {
        "profile": {
            "status": "ok",
            "company": copy.deepcopy(COMPANY),
            "missing_fields": ["credit_rating"],
        }
    }

    def profile(company_id):
        calls["events"].append("profile")
        calls["profile"].append(company_id)
        return copy.deepcopy(state["profile"])

    def collect(dialogue, known_slots, context):
        calls["events"].append("gemini")
        calls["collect"].append(
            (
                copy.deepcopy(dialogue),
                copy.deepcopy(known_slots),
                copy.deepcopy(context),
            )
        )
        missing = ["goal", "amount", "term_months"]
        for field in FIELDS[3:]:
            present = (
                (
                    known_slots.get("annual_revenue") is not None
                    or known_slots.get("monthly_revenue") is not None
                )
                if field == "revenue"
                else known_slots.get(field) is not None
            )
            if not present:
                missing.append(field)
        return {
            "status": "ok",
            "stage": "collecting",
            "content": "Расскажите о запросе кредита.",
            "goal": None,
            "slots": known_slots.copy(),
            "missing_fields": missing,
            "unknown_fields": [],
            "model": "test-gemini",
            "error": None,
        }

    def forbidden(*args, **kwargs):
        pytest.fail("profile lookup or incomplete intake must not call model/catalog")

    monkeypatch.setattr(api, "fetch_profile", profile)
    monkeypatch.setattr(chat, "collect", collect)
    monkeypatch.setattr(api, "get_classifier", forbidden)
    monkeypatch.setattr(api, "retrieve_catalog", forbidden)
    monkeypatch.setattr(chat, "retrieve_catalog", forbidden)
    client = TestClient(
        api.create_app(
            chat_mode="intake",
            backend="transformer",
            exchange_path=tmp_path / "exchange.sqlite3",
        )
    )
    return client, state, calls


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_backend_profile_is_fetched_before_gemini_and_skips_existing_business(
    profile_flow, path
):
    client, _, calls = profile_flow
    response = client.post(path, json=envelope(path), headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert calls["events"] == ["profile", "gemini"]
    assert calls["profile"] == [COMPANY_ID]
    assert payload["profile"]["status"] == "ok"
    assert payload["missing_fields"] == ["goal", "amount", "term_months"]
    assert payload["business"]["business_age_months"] == 36
    assert payload["business"]["credit_rating"] is None
    assert calls["collect"][0][1] == {
        "legal_form": "ooo",
        "industry": "Торговля",
        "annual_revenue": 24_000_000,
        "business_age_months": 36,
        "collateral": "none",
    }


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_found_database_profile_overrides_supplied_company_context(profile_flow, path):
    client, _, calls = profile_flow
    forged = {
        **COMPANY,
        "business_age_months": 900,
        "annual_revenue": 99,
        "credit_rating": "A",
    }
    response = client.post(
        path, json=envelope(path, context={"company": forged}), headers=HEADERS
    )
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["business"]["business_age_months"] == 36
    assert payload["business"]["annual_revenue"] == 24_000_000
    assert payload["business"]["credit_rating"] is None
    context = calls["collect"][0][2]["company"]
    assert context["business_age_months"] == 36 and context.get("credit_rating") is None


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_company_not_found_clears_supplied_context_and_asks_all_fields(
    profile_flow, path
):
    client, state, calls = profile_flow
    state["profile"] = {"status": "not_found", "company": None, "missing_fields": []}
    response = client.post(
        path, json=envelope(path, context={"company": COMPANY}), headers=HEADERS
    )
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["profile"]["status"] == "not_found"
    assert set(payload["missing_fields"]) == set(FIELDS)
    assert calls["collect"][0][1] == {}
    assert not calls["collect"][0][2].get("company")
    assert payload["business"]["business_age_months"] is None


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_no_company_id_and_no_context_asks_all_without_database_request(
    profile_flow, path, monkeypatch
):
    client, _, calls = profile_flow
    monkeypatch.delenv("CREDIT_AI_API_KEY")
    response = client.post(path, json=envelope(path, company_id=None))
    assert response.status_code == 200
    assert set(response.json()["payload"]["missing_fields"]) == set(FIELDS)
    assert calls["events"] == ["gemini"] and not calls["profile"]
    assert calls["collect"][0][1] == {}


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_no_id_preserves_legacy_trusted_backend_context(profile_flow, path):
    client, _, calls = profile_flow
    response = client.post(
        path,
        json=envelope(path, company_id=None, context={"company": COMPANY}),
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["payload"]["missing_fields"] == [
        "goal",
        "amount",
        "term_months",
    ]
    assert calls["events"] == ["gemini"] and not calls["profile"]


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_partial_profile_does_not_invent_age_rating_or_revenue(profile_flow, path):
    client, state, calls = profile_flow
    state["profile"] = {
        "status": "ok",
        "company": {"name": "Новая компания", "legal_form": "ip"},
        "missing_fields": ["business_age_months", "credit_rating"],
    }
    response = client.post(path, json=envelope(path), headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert "legal_form" not in payload["missing_fields"]
    assert {"industry", "revenue", "business_age_months", "collateral"} <= set(
        payload["missing_fields"]
    )
    assert "credit_rating" not in payload["missing_fields"]
    assert calls["collect"][0][1] == {"legal_form": "ip"}
    assert payload["business"]["business_age_months"] is None


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
@pytest.mark.parametrize(
    "code", ["timeout", "upstream_http_401", "upstream_http_403", "invalid_response"]
)
def test_backend_failures_do_not_become_empty_profile_or_call_gemini(
    profile_flow, path, code
):
    client, state, calls = profile_flow
    state["profile"] = {
        "status": "unavailable",
        "company": None,
        "error": {"code": code},
    }
    response = client.post(path, json=envelope(path), headers=HEADERS)
    assert response.status_code == 502
    assert response.json()["detail"] == "backend_profile_unavailable"
    assert calls["events"] == ["profile"] and not calls["collect"]


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_id_requires_configured_service_key_even_on_loopback(
    profile_flow, path, monkeypatch
):
    client, _, calls = profile_flow
    monkeypatch.delenv("CREDIT_AI_API_KEY")
    assert client.post(path, json=envelope(path)).status_code == 503
    assert not calls["events"]


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_id_rejects_missing_or_wrong_bearer_before_profile_lookup(profile_flow, path):
    client, _, calls = profile_flow
    assert client.post(path, json=envelope(path)).status_code == 401
    assert (
        client.post(
            path, json=envelope(path), headers={"Authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    assert not calls["events"]


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_invalid_company_uuid_is_rejected_without_external_calls(profile_flow, path):
    client, _, calls = profile_flow
    response = client.post(
        path, json=envelope(path, company_id="not-a-uuid"), headers=HEADERS
    )
    assert response.status_code == 422
    assert not calls["events"]


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_cached_reply_does_not_reload_profile_or_call_gemini_again(profile_flow, path):
    client, state, calls = profile_flow
    first = client.post(path, json=envelope(path), headers=HEADERS)
    assert first.status_code == 200
    state["profile"]["company"]["business_age_months"] = 72
    retry = envelope(path)
    retry["created_at"] = "2026-10-19T12:01:00Z"
    response = client.post(path, json=retry, headers=HEADERS)
    assert response.status_code == 200 and response.json() == first.json()
    assert calls["events"] == ["profile", "gemini"]


@pytest.mark.parametrize("path", ["/chat/start", "/chat"])
def test_backend_failure_can_retry_same_request_id_after_recovery(profile_flow, path):
    client, state, calls = profile_flow
    state["profile"] = {"status": "unavailable", "company": None}
    assert client.post(path, json=envelope(path), headers=HEADERS).status_code == 502
    state["profile"] = {
        "status": "ok",
        "company": copy.deepcopy(COMPANY),
        "missing_fields": ["credit_rating"],
    }
    response = client.post(path, json=envelope(path), headers=HEADERS)
    assert response.status_code == 200
    assert calls["events"] == ["profile", "profile", "gemini"]


@pytest.mark.parametrize("company", [None, {**COMPANY, "business_age_months": 3000}])
def test_invalid_successful_profile_fails_closed_before_gemini(profile_flow, company):
    client, state, calls = profile_flow
    state["profile"] = {"status": "ok", "company": company, "missing_fields": []}
    response = client.post("/chat/start", json=envelope("/chat/start"), headers=HEADERS)
    assert response.status_code == 502
    assert response.json()["detail"] == "backend_profile_unavailable"
    assert calls["events"] == ["profile"] and not calls["collect"]
