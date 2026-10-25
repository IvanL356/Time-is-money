"""Actual company contracts from backend, integration and data_base branches."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from credit_intent import profile
from credit_intent.schemas import ChatPayload

COMPANY_ID = "027a9270-fb6a-49ed-a914-f7866d94d000"
OTHER_ID = "027a9270-fb6a-49ed-a914-f7866d94d001"
CURRENT = {
    "id": COMPANY_ID,
    "legal_form": "ooo",
    "name": "Кофейня «Зерно»",
    "activity": "Общественное питание",
    "created_at": "2020-01-01T00:00:00Z",
}
FINANCES = {
    "company_id": COMPANY_ID,
    "months": [
        {"month": "2026-09-01", "revenue": 2500000, "profit": -100000, "pmkm": -12.3},
    ],
    "pmkm": -12.3,
    "recommended_strategy": "profitability",
}
LEGACY = {
    "id": COMPANY_ID,
    "name": "ООО «Ромашка»",
    "inn": "7701234567",
    "legal_form": "ooo",
    "okved": "47.11",
    "region": "Москва",
    "registration_date": "2020-04-01",
    "annual_revenue": 24000000,
    "employees_count": 6,
    "has_collateral": False,
    "business_age_months": 78,
    "business_size": "micro",
    "created_at": "2026-10-01T00:00:00Z",
}


@pytest.fixture
def configure(monkeypatch):
    monkeypatch.setenv("CREDIT_BACKEND_URL", "http://backend.test/api")
    monkeypatch.setenv("CREDIT_BACKEND_TOKEN", "private-jwt-value")
    monkeypatch.delenv("CREDIT_BACKEND_TIMEOUT_SECONDS", raising=False)
    actual_client = httpx.Client
    calls = []
    options = []

    def install(
        company=CURRENT, finances=FINANCES, *, company_status=200, finance_status=200
    ):
        def handle(request):
            calls.append(request)
            is_finances = request.url.path.endswith("/finances")
            return httpx.Response(
                finance_status if is_finances else company_status,
                json=finances if is_finances else company,
            )

        def client(**kwargs):
            options.append(kwargs)
            return actual_client(transport=httpx.MockTransport(handle), **kwargs)

        monkeypatch.setattr(profile.httpx, "Client", client)
        return calls, options

    return install


def test_latest_backend_finances_are_whitelisted(configure):
    calls, options = configure()
    result = profile.fetch_profile(COMPANY_ID)
    assert result["status"] == "ok"
    assert result["missing_fields"] == ["credit_rating", "business_age_months"]
    company = result["company"]
    assert company == {
        "id": COMPANY_ID,
        "name": CURRENT["name"],
        "legal_form": "ooo",
        "activity": CURRENT["activity"],
        "finances": FINANCES["months"],
        "recommended_strategy": "profitability",
    }
    assert (
        "annual_revenue" not in company
    )  # Six months cannot replace the backend's 12-month profile.
    assert [r.url.path for r in calls] == [
        f"/api/companies/{COMPANY_ID}",
        f"/api/companies/{COMPANY_ID}/finances",
    ]
    assert all(r.headers["authorization"] == "Bearer private-jwt-value" for r in calls)
    assert all(r.method == "GET" for r in calls)
    assert options[0]["trust_env"] is False
    assert options[0]["follow_redirects"] is False
    assert 0 < options[0]["timeout"] <= 10


def test_legacy_registration_age_is_kept_without_private_fields(configure):
    configure(company=LEGACY, finance_status=404)
    result = profile.fetch_profile(COMPANY_ID)
    assert result["status"] == "ok"
    assert result["company"]["business_age_months"] == 78
    assert result["company"]["annual_revenue"] == 24000000
    assert result["company"]["has_collateral"] is False
    assert result["missing_fields"] == ["credit_rating"]
    assert (
        not {
            "inn",
            "registration_date",
            "employees_count",
            "created_at",
            "region",
            "okved",
        }
        & result["company"].keys()
    )


def test_explicit_rating_and_zero_age_are_known(configure):
    configure(
        company={**CURRENT, "credit_rating": "A", "business_age_months": 0},
        finance_status=404,
    )
    result = profile.fetch_profile(COMPANY_ID)
    assert result["missing_fields"] == []
    assert result["company"]["credit_rating"] == "A"
    assert result["company"]["business_age_months"] == 0


def test_integration_company_without_created_at_is_supported(configure):
    configure(
        company={key: value for key, value in CURRENT.items() if key != "created_at"}
    )
    assert profile.fetch_profile(COMPANY_ID)["status"] == "ok"


@pytest.mark.parametrize("key", ["credit_rating", "business_age_months"])
def test_null_values_stay_unknown(configure, key):
    configure(company={**CURRENT, key: None}, finance_status=404)
    result = profile.fetch_profile(COMPANY_ID)
    assert key in result["missing_fields"]
    assert key not in result["company"]


@pytest.mark.parametrize(
    "where,status",
    [("company", 401), ("company", 403), ("finances", 401), ("finances", 403)],
)
def test_auth_failures_never_return_partial_company(configure, where, status):
    kwargs = {"company_status" if where == "company" else "finance_status": status}
    configure(**kwargs)
    result = profile.fetch_profile(COMPANY_ID)
    assert result["status"] == "unauthorized"
    assert result["company"] is None
    assert "private-jwt-value" not in json.dumps(result)


@pytest.mark.parametrize("where", ["company", "finances"])
def test_wrong_company_id_rejects_all_context(configure, where):
    configure(
        company={**CURRENT, "id": OTHER_ID} if where == "company" else CURRENT,
        finances={**FINANCES, "company_id": OTHER_ID}
        if where == "finances"
        else FINANCES,
    )
    result = profile.fetch_profile(COMPANY_ID)
    assert result["status"] == "unavailable"
    assert result["company"] is None


@pytest.mark.parametrize("status", [301, 302, 307, 500])
def test_company_http_errors_are_redacted(configure, status):
    configure(
        company={"error": "private-jwt-value private backend exception"},
        company_status=status,
    )
    result = profile.fetch_profile(COMPANY_ID)
    assert result == {
        "status": "unavailable",
        "company": None,
        "missing_fields": ["credit_rating", "business_age_months"],
    }


def test_missing_token_never_contacts_backend(configure, monkeypatch):
    calls, _ = configure()
    monkeypatch.delenv("CREDIT_BACKEND_TOKEN")
    assert profile.fetch_profile(COMPANY_ID)["status"] == "not_configured"
    assert calls == []


def test_missing_url_never_contacts_backend(configure, monkeypatch):
    calls, _ = configure()
    monkeypatch.delenv("CREDIT_BACKEND_URL")
    monkeypatch.delenv("CREDIT_CATALOG_URL", raising=False)
    assert profile.fetch_profile(COMPANY_ID)["status"] == "not_configured"
    assert calls == []


def test_catalog_base_fallback_keeps_path_prefix(configure, monkeypatch):
    calls, _ = configure()
    monkeypatch.delenv("CREDIT_BACKEND_URL")
    monkeypatch.setenv("CREDIT_CATALOG_URL", "http://backend.test/custom-prefix/")
    assert profile.fetch_profile(COMPANY_ID)["status"] == "ok"
    assert calls[0].url.path == f"/custom-prefix/companies/{COMPANY_ID}"


@pytest.mark.parametrize("company_id", ["../other", "not-a-uuid", None, 123])
def test_invalid_id_never_contacts_backend(configure, company_id):
    calls, _ = configure()
    assert profile.fetch_profile(company_id)["status"] == "unavailable"
    assert calls == []


@pytest.mark.parametrize("timeout", ["0", "11", "NaN", "inf", "garbage"])
def test_bad_timeout_never_contacts_backend(configure, monkeypatch, timeout):
    calls, _ = configure()
    monkeypatch.setenv("CREDIT_BACKEND_TIMEOUT_SECONDS", timeout)
    assert profile.fetch_profile(COMPANY_ID)["status"] == "unavailable"
    assert calls == []


@pytest.mark.parametrize(
    "base",
    [
        "file:///private",
        "http://user:password@backend.test",
        "http://backend.test?token=secret",
        "http://backend.test/#fragment",
    ],
)
def test_invalid_url_never_contacts_backend(configure, monkeypatch, base):
    calls, _ = configure()
    monkeypatch.setenv("CREDIT_BACKEND_URL", base)
    assert profile.fetch_profile(COMPANY_ID)["status"] == "unavailable"
    assert calls == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("business_age_months", -1),
        ("business_age_months", True),
        ("credit_rating", "AAA"),
        ("annual_revenue", -1),
    ],
)
def test_invalid_profile_fields_rejected(configure, field, value):
    configure(company={**CURRENT, field: value})
    assert profile.fetch_profile(COMPANY_ID)["status"] == "unavailable"


def test_response_size_is_bounded(configure):
    configure(company={**CURRENT, "unexpected": "x" * 100001})
    assert profile.fetch_profile(COMPANY_ID)["status"] == "unavailable"


def test_network_failure_is_redacted(configure, monkeypatch):
    configure()

    def fail(**kwargs):
        raise httpx.ConnectError("private-jwt-value sensitive proxy credentials")

    monkeypatch.setattr(profile.httpx, "Client", fail)
    assert profile.fetch_profile(COMPANY_ID) == {
        "status": "unavailable",
        "company": None,
        "missing_fields": ["credit_rating", "business_age_months"],
    }


def test_missing_company_is_not_found_without_fetching_finances(configure):
    calls, _ = configure(
        company={"detail": "private-jwt-value sensitive internal not-found message"},
        company_status=404,
    )
    result = profile.fetch_profile(COMPANY_ID)
    assert result == {
        "status": "not_found",
        "company": None,
        "missing_fields": ["credit_rating", "business_age_months"],
    }
    assert len(calls) == 1 and not calls[0].url.path.endswith("/finances")
    assert "private-jwt-value" not in json.dumps(result)


def test_missing_legacy_finances_route_is_not_a_missing_company(configure):
    calls, _ = configure(company=LEGACY, finance_status=404)
    result = profile.fetch_profile(COMPANY_ID)
    assert result["status"] == "ok"
    assert result["company"]["id"] == COMPANY_ID
    assert result["company"]["business_age_months"] == 78
    assert len(calls) == 2


def test_chat_payload_accepts_optional_company_uuid():
    request = {"messages": [{"role": "user", "content": "Нужен кредит"}]}
    assert ChatPayload.model_validate(request).company_id is None
    parsed = ChatPayload.model_validate({**request, "company_id": COMPANY_ID})
    assert str(parsed.company_id) == COMPANY_ID
    assert parsed.model_dump(mode="json")["company_id"] == COMPANY_ID
    assert (
        ChatPayload.model_validate({**request, "company_id": None}).company_id is None
    )


@pytest.mark.parametrize(
    "company_id", ["../other", "not-a-uuid", "https://evil.test/company", 123, ""]
)
def test_chat_payload_rejects_invalid_company_id_before_lookup(configure, company_id):
    calls, _ = configure()
    with pytest.raises(ValidationError):
        ChatPayload.model_validate(
            {
                "messages": [{"role": "user", "content": "кредит"}],
                "company_id": company_id,
            }
        )
    assert calls == []
