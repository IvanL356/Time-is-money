"""Лимиты по стратегиям: формулы бизнес-аналитика для трёх продуктов MVP — экспресс-кредита,
оборотного и инвестиционного (app/modules/recommendations/domain/strategy_limits.py)."""

import os

import pytest
from httpx import AsyncClient

from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.companies.domain.constants import Strategy
from app.modules.recommendations.domain.strategy_limits import PRODUCTS, CheckStatus, GradeSource, calculate
from app.modules.scoring.domain.constants import RiskGrade
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_decisions import submit_scenario

# P̄ = 125 000, P₁ = 100 000 < P₆ = 150 000; R̄ = 1 200 000, за 6 месяцев — 7 200 000
REVENUES = [1_200_000] * 6
PROFITS = [100_000, 110_000, 120_000, 130_000, 140_000, 150_000]


def by_slug(result) -> dict:
    return {item.product_slug: item for item in result.products}


def statuses(item) -> dict[str, CheckStatus]:
    return {check.code: check.status for check in item.checks}


def test_three_products_are_in_catalog():
    catalog = {product["slug"]: product for product in CREDIT_PRODUCTS}
    for product in PRODUCTS:
        assert product.product_slug in catalog, product.title
        terms = catalog[product.product_slug]
        assert terms["min_term_months"] <= product.term_months <= terms["max_term_months"], product.title


def test_formulas_from_analyst_table():
    products = by_slug(calculate(REVENUES, PROFITS, Strategy.GROWTH, RiskGrade.A))

    express = products["express-loan"]
    assert express.available and express.strategy == Strategy.BALANCE
    # PMT = P̄ × 30 %; «сумма до» = min(PMT × 5,6; 0,3 × R̄)
    assert (express.monthly_payment, express.limit_by_payment, express.limit_by_revenue) == (
        37_500,
        210_000,
        360_000,
    )
    assert express.limit == 210_000 and express.displayed_load == 30.0

    working = products["working-capital"]
    # PMT = P̄ × 0,46; min(PMT × 10,8; 1,0 × R̄) = 621 000 → вниз до 10 000
    assert (working.monthly_payment, working.limit_by_payment, working.limit) == (57_500, 621_000, 620_000)
    assert working.displayed_load == 46.0

    investment = products["investment"]
    # База P̄ × 1,3 = 162 500; PMT = база × 0,59; min(PMT × 27,8; 4,0 × R̄)
    assert (investment.profit_base, investment.monthly_payment) == (162_500, 95_875)
    assert (investment.limit_by_payment, investment.limit_by_revenue) == (2_665_325, 4_800_000)
    assert investment.limit == 2_660_000
    assert investment.displayed_load == 76.7, "в интерфейсе ≈ 77 % от текущей прибыли"
    assert investment.matches_company_strategy and not express.matches_company_strategy


@pytest.mark.parametrize(
    ("grade", "score", "available"),
    [
        (RiskGrade.A, 99, {"express-loan", "working-capital", "investment"}),
        (RiskGrade.B, 66, {"express-loan"}),
        (RiskGrade.C, 33, set()),
        (RiskGrade.D, 33, set()),
        (RiskGrade.E, 33, set()),
    ],
)
def test_score_comes_from_risk_grade(grade, score, available):
    result = calculate(REVENUES, PROFITS, grade=grade, grade_source=GradeSource.APPLICATION)
    assert (result.grade, result.score, result.grade_source) == (grade, score, GradeSource.APPLICATION)
    assert {item.product_slug for item in result.products if item.available} == available
    for item in result.products:
        expected = CheckStatus.PASSED if item.product_slug in available else CheckStatus.FAILED
        assert statuses(item)["min_score"] == expected


def test_express_payment_depends_on_score():
    express = by_slug(calculate(REVENUES, PROFITS, grade=RiskGrade.B))["express-loan"]
    # PMT = P̄ × min(66 % − 40 %, 30 %) = P̄ × 26 %
    assert (express.debt_burden, express.monthly_payment, express.limit) == (26.0, 32_500, 180_000)
    # Класс A: min(99 % − 40 %, 30 %) = 30 %
    assert by_slug(calculate(REVENUES, PROFITS, grade=RiskGrade.A))["express-loan"].debt_burden == 30.0


def test_without_grade_score_is_not_checked():
    result = calculate(REVENUES, PROFITS)
    assert (result.grade, result.score, result.grade_source) == (None, None, None)
    for item in result.products:
        assert statuses(item)["min_score"] == CheckStatus.NOT_EVALUATED and item.available


@pytest.mark.parametrize(
    ("profits", "revenues", "slug", "failed"),
    [
        ([-10_000] * 6, REVENUES, "express-loan", "avg_profit_positive"),
        ([200_000] * 5 + [-1], REVENUES, "working-capital", "last_profit_not_negative"),
        (PROFITS, [400_000] * 6, "working-capital", "revenue_6m_3m"),
        ([150_000, *PROFITS[1:5], 150_000], REVENUES, "investment", "profit_growth"),
        (PROFITS, [900_000] * 6, "investment", "avg_revenue_1m"),
    ],
)
def test_unmet_condition_closes_product(profits, revenues, slug, failed):
    item = by_slug(calculate(revenues, profits, grade=RiskGrade.A))[slug]
    assert statuses(item)[failed] == CheckStatus.FAILED
    assert not item.available and item.monthly_payment is None and item.limit is None


def test_six_months_are_required():
    result = calculate(REVENUES[:5], PROFITS[:5])
    assert result.months == 5
    for item in result.products:
        assert statuses(item)["months"] == CheckStatus.FAILED and not item.available


def test_last_six_months_are_used():
    older = by_slug(calculate([0, *REVENUES], [-1_000_000, *PROFITS]))
    assert older["express-loan"].limit == by_slug(calculate(REVENUES, PROFITS))["express-loan"].limit


async def test_client_endpoint(demo_client: AsyncClient, companies: dict, stranger: AsyncClient):
    company = companies["ООО «СтройДом»"]
    url = f"/api/v1/companies/{company['id']}/recommendations/strategy-limits"
    resp = await demo_client.get(url)
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"] == "strategy-limits-v1" and body["months"] == 6
    assert [item["product_slug"] for item in body["products"]] == [
        "express-loan",
        "working-capital",
        "investment",
    ]
    assert body["grade"] in "ABCDE" and body["grade_source"] in ("application", "profile")
    assert (await stranger.get(url)).status_code == 404


async def test_company_without_applications_gets_preliminary_grade(auth_client: AsyncClient):
    company = {"legal_form": "ip", "name": "Пекарня «Колос»", "activity": "Общественное питание"}
    company_id = (await auth_client.post("/api/v1/companies", json=company)).json()["id"]
    body = (await auth_client.get(f"/api/v1/companies/{company_id}/recommendations/strategy-limits")).json()
    assert body["grade_source"] == "profile" and body["grade"] is not None
    assert body["months"] == 0 and not any(item["available"] for item in body["products"])


async def test_grade_from_application_scoring(client: AsyncClient):
    password = os.environ["DEMO_USER_PASSWORD"]
    async with (
        await login(client, f"owner@{TEST_DOMAIN}", password) as owner,
        await login(client, f"manager@{TEST_DOMAIN}", password) as manager,
    ):
        body = await submit_scenario(owner, 4)
        card = (await manager.get(f"/api/v1/bank/applications/{body['id']}")).json()
        url = f"/api/v1/companies/{body['company_id']}/recommendations/strategy-limits"
        client_limits = (await owner.get(url)).json()

    limits = card["strategy_limits"]
    assert (limits["grade"], limits["grade_source"]) == (card["risk"]["grade"], "application")
    assert limits == calculate(
        [month["revenue"] for month in card["company"]["finances"]],
        [month["profit"] for month in card["company"]["finances"]],
        card["company"]["recommended_strategy"],
        card["risk"]["grade"],
        GradeSource.APPLICATION,
    ).model_dump(mode="json"), "менеджеру — по снимку профиля и оценке этой заявки"
    assert (client_limits["grade"], client_limits["grade_source"]) == (card["risk"]["grade"], "application")
