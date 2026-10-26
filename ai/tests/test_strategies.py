"""Backend strategy contract: no invented products, scores, rates or collateral."""

import copy
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from credit_intent import strategies as s

FIXTURE = Path(__file__).parent / "fixtures/strategy_limits_v1.json"
COMPANY_ID = "4359a780-a28d-4d94-832f-3bbdb8991b3c"


@pytest.fixture
def snapshot():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_actual_backend_fixture_maps_only_three_products(snapshot):
    result = s.compare(s.StrategyLimits.model_validate(snapshot))
    assert len(result["products"]) == 3
    assert {(p["product_slug"], p["strategy"]) for p in result["products"]} == {
        ("express-loan", "balance"),
        ("working-capital", "profitability"),
        ("investment", "growth"),
    }
    assert result["recommended"]["product_slug"] == "investment"
    assert result["ranking_basis"] == "shared_customer_score"
    assert all(p["score"] is None for p in result["products"])
    assert result["customer_score"] == 99
    assert not result["is_credit_decision"]


def test_real_separate_scores_beat_strategy_match_and_input_order(snapshot):
    for product, score in zip(snapshot["products"], [0.9, 0.8, 0.7], strict=True):
        product["score"] = score
    snapshot["products"].reverse()
    result = s.compare(s.StrategyLimits.model_validate(snapshot))
    assert result["recommended"]["product_slug"] == "express-loan"
    assert result["ranking_basis"] == "product_score"


def test_partial_product_scores_do_not_pretend_to_be_comparable(snapshot):
    snapshot["products"][0]["score"] = 0.99
    result = s.compare(s.StrategyLimits.model_validate(snapshot))
    assert result["status"] == "incomplete_scores" and result["recommended"] is None


def test_score_tie_uses_lower_known_load_then_stable_order(snapshot):
    snapshot["company_strategy"] = None
    snapshot["products"][0]["displayed_load"] = None
    result = s.compare(s.StrategyLimits.model_validate(snapshot))
    assert result["recommended"]["product_slug"] == "working-capital"
    for p in snapshot["products"]:
        p["displayed_load"] = 30
    snapshot["products"].reverse()
    assert (
        s.compare(s.StrategyLimits.model_validate(snapshot))["recommended"][
            "product_slug"
        ]
        == "express-loan"
    )


def test_unknown_score_never_becomes_approval(snapshot):
    snapshot["score"] = snapshot["grade"] = snapshot["grade_source"] = None
    for p in snapshot["products"]:
        p["checks"][0]["status"] = "not_evaluated"
    result = s.compare(s.StrategyLimits.model_validate(snapshot))
    assert result["recommended"] is None
    assert all(not p["eligible"] for p in result["products"])


def test_unavailable_product_is_not_selected_even_with_highest_score(snapshot):
    p = snapshot["products"][2]
    p.update(available=False, limit=None, monthly_payment=None, score=1)
    next(c for c in p["checks"] if c["code"] == "profit_growth")["status"] = "failed"
    for item in snapshot["products"][:2]:
        item["score"] = 0.5
    result = s.compare(s.StrategyLimits.model_validate(snapshot))
    assert result["recommended"]["product_slug"] == "express-loan"


@pytest.mark.parametrize(
    "mutation",
    [
        "duplicate",
        "strategy",
        "nan",
        "missing",
        "failed_available",
        "inconsistent_score",
    ],
)
def test_corrupt_backend_calculations_are_rejected(snapshot, mutation):
    if mutation == "duplicate":
        snapshot["products"][1] = copy.deepcopy(snapshot["products"][0])
    if mutation == "strategy":
        snapshot["products"][0]["strategy"] = "growth"
    if mutation == "nan":
        snapshot["products"][0]["rate"] = float("nan")
    if mutation == "missing":
        snapshot["products"][0]["limit"] = None
    if mutation == "failed_available":
        snapshot["products"][0]["checks"][0]["status"] = "failed"
    if mutation == "inconsistent_score":
        snapshot["score"] = 0
    with pytest.raises(ValidationError):
        s.StrategyLimits.model_validate(snapshot)


def test_calculator_choice_cannot_override_backend_numbers(snapshot):
    calculator = s.CalculatorChoice(
        product_slug="express-loan", amount=100000, term_months=18, rate=1
    )
    result = s.compare(s.StrategyLimits.model_validate(snapshot), calculator=calculator)
    chosen = next(p for p in result["products"] if p["product_slug"] == "express-loan")
    assert chosen["rate"] == 21.5 and chosen["term_months"] == 6
    assert result["comparison"]["status"] == "needs_review"
    assert result["comparison"]["differences"] == ["different_term", "different_rate"]


def test_requested_amount_excludes_too_small_limits(snapshot):
    snapshot["company_strategy"] = "balance"
    calculator = s.CalculatorChoice(product_slug="express-loan", amount=800000)
    result = s.compare(s.StrategyLimits.model_validate(snapshot), calculator=calculator)
    assert result["recommended"]["product_slug"] == "investment"
    assert "amount_above_limit" in result["comparison"]["differences"]
    calculator.amount = 10_000_000
    result = s.compare(s.StrategyLimits.model_validate(snapshot), calculator=calculator)
    assert (
        result["recommended"] is None
        and result["status"] == "requested_amount_above_limits"
    )


def test_selected_best_is_not_arbitrarily_replaced(snapshot):
    result = s.compare(s.StrategyLimits.model_validate(snapshot), selected="growth")
    assert result["comparison"]["status"] == "best"


@pytest.fixture
def transport(monkeypatch, snapshot):
    monkeypatch.setenv("CREDIT_BACKEND_URL", "http://backend:8000/api/v1")
    monkeypatch.setenv("CREDIT_BACKEND_TOKEN", "private-test-token")
    actual = httpx.Client
    calls, options = [], []

    def install(status=200, body=None, error=None):
        def handle(request):
            calls.append(request)
            if error:
                raise error
            return httpx.Response(status, json=snapshot if body is None else body)

        def client(**kwargs):
            options.append(kwargs)
            return actual(transport=httpx.MockTransport(handle), **kwargs)

        monkeypatch.setattr(s.httpx, "Client", client)
        return calls, options

    return install


def test_fetch_exact_authenticated_read_only_contract(transport):
    calls, options = transport()
    result = s.fetch_strategy_limits(COMPANY_ID)
    assert result["status"] == "ok"
    assert calls[0].method == "GET"
    assert (
        str(calls[0].url)
        == f"http://backend:8000/api/v1/companies/{COMPANY_ID}/recommendations/strategy-limits"
    )
    assert calls[0].headers["Authorization"] == "Bearer private-test-token"
    assert options[0]["trust_env"] is False and options[0]["follow_redirects"] is False
    assert "private-test-token" not in json.dumps(result)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, "unauthorized"),
        (403, "unauthorized"),
        (404, "not_found"),
        (500, "unavailable"),
        (302, "unavailable"),
    ],
)
def test_backend_failure_does_not_use_stub_products(transport, status, expected):
    transport(status=status)
    assert s.fetch_strategy_limits(COMPANY_ID) == {"status": expected, "limits": None}


def test_malformed_body_and_timeout_are_explicit(transport):
    transport(body={"products": []})
    assert s.fetch_strategy_limits(COMPANY_ID)["status"] == "unavailable"
    transport(error=httpx.ReadTimeout("secret upstream body"))
    assert s.fetch_strategy_limits(COMPANY_ID) == {
        "status": "unavailable",
        "limits": None,
    }


@pytest.mark.parametrize(
    "base",
    [
        "https://user:secret@example.com",
        "http://backend/api?token=secret",
        "http://backend/api#fragment",
    ],
)
def test_caller_urls_cannot_receive_credentials(transport, monkeypatch, base):
    calls, _ = transport()
    monkeypatch.setenv("CREDIT_BACKEND_URL", base)
    assert s.fetch_strategy_limits(COMPANY_ID)["status"] == "unavailable" and not calls
