"""data_base CreditProductRead fixtures and public /credits/products contract."""
from __future__ import annotations

from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import MagicMock
import json

import pytest

from credit_intent.catalog import retrieve_catalog


# All terms below are copied from origin/data_base:src/credits/seed_data.py.
# The UUID is a fixture identity; production identities come only from the API.
@pytest.fixture
def investment():
    return {
        "id": "37d17eda-ccf7-4f83-8fc4-e9b7de69d99a", "slug": "investment",
        "name": "Инвестиционный кредит", "product_type": "investment",
        "description": "Долгосрочное финансирование развития: недвижимость, модернизация, "
                       "открытие новых точек. Требуется залог.",
        "min_amount": 5_000_000, "max_amount": 500_000_000,
        "min_term_months": 12, "max_term_months": 120,
        "rate_from": 16.5, "rate_to": 22.0, "requires_collateral": True,
        "min_business_age_months": 24, "min_annual_revenue": 60_000_000,
        "legal_forms": ["ooo", "ao"],
        "purposes": ["real_estate", "expansion", "equipment", "refinancing"],
        "decision_days": 7,
    }


@pytest.fixture
def working():
    return {
        "id": "45bc7723-9f52-4a03-9d43-a9076741b59d", "slug": "working-capital",
        "name": "Кредит на пополнение оборотных средств", "product_type": "working_capital",
        "description": "Закупка товара, сырья, выплата зарплат — для регулярного бизнес-цикла.",
        "min_amount": 1_000_000, "max_amount": 150_000_000,
        "min_term_months": 3, "max_term_months": 36,
        "rate_from": 18.0, "rate_to": 24.0, "requires_collateral": False,
        "min_business_age_months": 12, "min_annual_revenue": 12_000_000,
        "legal_forms": ["ooo", "ao", "ip"],
        "purposes": ["working_capital", "tender", "cash_gap"], "decision_days": 3,
    }


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("CREDIT_CATALOG_URL", "http://catalog.test:8000")
    monkeypatch.delenv("CREDIT_CATALOG_TOKEN", raising=False)
    monkeypatch.delenv("CREDIT_CATALOG_TIMEOUT_SECONDS", raising=False)
    opener = MagicMock()
    monkeypatch.setattr("credit_intent.catalog.build_opener", lambda *args: opener)

    def respond(records):
        opener.open.return_value.__enter__.return_value = BytesIO(json.dumps(records).encode())
    opener.respond = respond
    return opener


def test_unconfigured_does_not_call_network(monkeypatch, api):
    monkeypatch.delenv("CREDIT_CATALOG_URL", raising=False)
    assert retrieve_catalog("investment")["status"] == "not_configured"
    api.open.assert_not_called()


@pytest.mark.parametrize("intent,clarify", [("consultation", False), ("investment", True), ("unknown", False)])
def test_uncertain_intent_does_not_fetch(api, intent, clarify):
    result = retrieve_catalog(intent, needs_clarification=clarify)
    assert result["status"] == "needs_clarification"
    assert result["products"] == []
    api.open.assert_not_called()


def test_refinance_uses_actual_db_purpose_and_returns_unchanged_terms(api, investment):
    api.respond([investment])
    result = retrieve_catalog("refinance", {"amount": 8_000_000, "term_months": 24})
    request = api.open.call_args.args[0]
    assert request.get_method() == "GET"
    assert urlsplit(request.full_url).path == "/credits/products"
    assert parse_qs(urlsplit(request.full_url).query) == {"purpose": ["refinancing"], "amount": ["8000000"]}
    assert api.open.call_args.kwargs["timeout"] == 3
    assert result == {"status": "ok", "source": "data_base", "products": [investment], "is_credit_decision": False}


def test_working_capital_filters_both_locally_and_on_api(api, working, investment):
    api.respond([working, investment])
    result = retrieve_catalog("working_capital", {"amount": 2_000_000, "term_months": 24})
    assert result["products"] == [working]
    assert parse_qs(urlsplit(api.open.call_args.args[0].full_url).query)["purpose"] == ["working_capital"]


def test_investment_includes_equipment_leasing_without_restricting_product_type(api, investment):
    leasing = {**investment, "product_type": "leasing", "purposes": ["equipment"]}
    api.respond([leasing])
    result = retrieve_catalog("investment")
    assert result["products"] == [leasing]
    assert not urlsplit(api.open.call_args.args[0].full_url).query


def test_overdraft_uses_type_and_never_other_cash_gap_product(api, working):
    overdraft = {**working, "product_type": "overdraft"}
    api.respond([working, overdraft])
    result = retrieve_catalog("overdraft")
    assert result["products"] == [overdraft]
    assert parse_qs(urlsplit(api.open.call_args.args[0].full_url).query) == {"product_type": ["overdraft"]}


def test_refined_purpose_matches_exactly_like_backend_cards(api, working, investment):
    # Overdraft intent with purpose cash_gap: every cash-gap product, as the backend's
    # recommendation cards show, not only product_type=overdraft.
    overdraft = {**working, "product_type": "overdraft", "purposes": ["cash_gap"]}
    api.respond([working, overdraft, investment])
    result = retrieve_catalog("overdraft", purpose="cash_gap")
    assert result["products"] == [working, overdraft]
    assert parse_qs(urlsplit(api.open.call_args.args[0].full_url).query) == {"purpose": ["cash_gap"]}

    leasing = {**investment, "product_type": "leasing", "purposes": ["equipment"]}
    api.respond([investment, leasing])
    assert retrieve_catalog("investment", purpose="real_estate")["products"] == [investment]


def test_unknown_refined_purpose_is_not_sent(api):
    assert retrieve_catalog("investment", purpose="crypto")["status"] == "needs_clarification"
    api.open.assert_not_called()


@pytest.mark.parametrize("slots", [
    {"term_months": 121}, {"term_months": 11}, {"amount": 4_999_999},
    {"amount": 500_000_001}, {"business_age_months": 23},
    {"annual_revenue": 59_999_999}, {"monthly_revenue": 4_000_000},
    {"monthly_revenue": 0}, {"business_age_months": 0},
    {"legal_form": "ip"}, {"collateral": "none"},
])
def test_known_restrictions_exclude_products(api, investment, slots):
    api.respond([investment])
    result = retrieve_catalog("investment", slots)
    assert result["status"] == "no_matches"
    assert result["products"] == []


def test_boundaries_are_inclusive(api, investment):
    api.respond([investment])
    slots = {"amount": 5_000_000, "term_months": 12, "business_age_months": 24,
             "monthly_revenue": 5_000_000, "legal_form": "ooo", "collateral": "yes"}
    assert retrieve_catalog("investment", slots)["products"] == [investment]


@pytest.mark.parametrize("error", [TimeoutError("secret-url"), URLError("secret-token"),
    HTTPError("secret-url", 401, "private body", {}, None)])
def test_upstream_error_is_safe(api, error):
    api.open.side_effect = error
    result = retrieve_catalog("investment")
    assert result["status"] == "unavailable"
    assert result["products"] == []
    assert "secret" not in json.dumps(result)


@pytest.mark.parametrize("data", [{"items": []}, [None], [{"name": "partial record"}]])
def test_invalid_contract_never_creates_products(api, data):
    api.respond(data)
    assert retrieve_catalog("investment")["status"] == "unavailable"


def test_empty_database_does_not_invent_fallback(api):
    api.respond([])
    assert retrieve_catalog("working_capital")["status"] == "no_matches"


def test_bearer_auth_and_timeout_configuration(monkeypatch, api):
    monkeypatch.setenv("CREDIT_CATALOG_TOKEN", "test-only-token")
    monkeypatch.setenv("CREDIT_CATALOG_TIMEOUT_SECONDS", "2.5")
    api.respond([])
    retrieve_catalog("investment")
    request = api.open.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer test-only-token"
    assert api.open.call_args.kwargs["timeout"] == 2.5


@pytest.mark.parametrize("timeout", ["0", "11", "NaN", "Infinity", "bad"])
def test_invalid_timeout_does_not_make_unbounded_request(monkeypatch, api, timeout):
    monkeypatch.setenv("CREDIT_CATALOG_TIMEOUT_SECONDS", timeout)
    assert retrieve_catalog("investment")["status"] == "unavailable"
    api.open.assert_not_called()


@pytest.mark.parametrize("url", ["file:///private/data", "https://user:password@example.test", "http://example.test?token=secret"])
def test_url_config_errors_are_safe(monkeypatch, api, url):
    monkeypatch.setenv("CREDIT_CATALOG_URL", url)
    assert retrieve_catalog("investment")["status"] == "unavailable"
    api.open.assert_not_called()


@pytest.mark.parametrize("field,value", [
    ("rate_from", float("nan")), ("rate_to", float("inf")),
    ("max_amount", 1), ("max_term_months", 1),
    ("requires_collateral", "false"), ("legal_forms", ["unknown"]),
])
def test_corrupt_product_never_becomes_recommendation(api, investment, field, value):
    api.respond([{**investment, field: value}])
    assert retrieve_catalog("investment")["status"] == "unavailable"


def test_invalid_json_is_unavailable(api):
    api.open.return_value.__enter__.return_value = BytesIO(b"<html>upstream error</html>")
    assert retrieve_catalog("investment")["status"] == "unavailable"


def test_oversized_response_is_unavailable(api):
    api.open.return_value.__enter__.return_value = BytesIO(b" " * 2_000_001)
    assert retrieve_catalog("investment")["status"] == "unavailable"


@pytest.mark.parametrize("amount", [True, -1, 12.5, float("nan"), "1000000", None])
def test_invalid_slot_is_not_sent_as_amount(api, amount):
    api.respond([])
    retrieve_catalog("working_capital", {"amount": amount})
    assert "amount" not in parse_qs(urlsplit(api.open.call_args.args[0].full_url).query)
