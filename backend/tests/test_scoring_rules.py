"""Скоринг и кредитная политика без БД и сети: правила из config/rules, расчёт — чистые функции.

Скоринг даёт только оценку риска и вклад факторов, политика решает, что предложить: исход,
сумму, срок, ставку, причины и подсказки."""

import copy
import hashlib
import uuid

import pytest

from app.core.money import annuity_payment
from app.core.rules import load_rules, rules_settings
from app.modules.catalog.domain.values import CreditProductData
from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.decisions.application.services import active_policy
from app.modules.decisions.domain.constants import DecisionOutcome
from app.modules.decisions.domain.policy import DecisionFacts, decide
from app.modules.scoring.application.services import active_ruleset
from app.modules.scoring.domain.facts import ScoringFacts, factor_values
from app.modules.scoring.domain.model import FACTOR_CODES, evaluate, parse_ruleset

RULESET = active_ruleset()
POLICY = active_policy()
# Все факторы в лучшей полосе
GOOD = {
    "business_age": 100,
    "revenue_trend": 10,
    "profitability": 12,
    "debt_burden": 5,
    "credit_history": 0,
    "current_overdue": 0,
    "credit_inquiries": 0,
    "tax_discipline": 0,
    "reliability": 0,
    "debt_discrepancy": 0,
}
GRADE_D = GOOD | {
    "business_age": 30,
    "revenue_trend": -10,
    "profitability": 2,
    "debt_burden": 25,
    "credit_history": 45,
    "credit_inquiries": 3,
}
GRADE_E = GOOD | {"credit_history": 100, "profitability": -5, "revenue_trend": -20}


def card(values: dict | None = None, *, is_partial: bool = False):
    return evaluate(RULESET, GOOD if values is None else values, is_partial=is_partial)


def product(slug: str = "working-capital") -> CreditProductData:
    data = next(item for item in CREDIT_PRODUCTS if item["slug"] == slug)
    return CreditProductData.model_validate({"id": uuid.uuid4(), "requires_collateral": False} | data)


def facts(**overrides) -> DecisionFacts:
    data = {
        "registry_status": "active",
        "registry_status_title": "Действующая",
        "current_overdue_days": 0,
        "tax_arrears": 0,
        "unreliable_info": False,
        "debt_discrepancy_pct": 0.0,
        "has_financial_statements": False,
        "annual_revenue": 60_000_000,
        "monthly_revenue": 5_000_000,
        "existing_monthly_payment": 100_000,
    } | overrides
    return DecisionFacts(**data)


def revenue(annual: int, payment: int = 0) -> dict:
    return {"annual_revenue": annual, "monthly_revenue": annual / 12, "existing_monthly_payment": payment}


# --- Правила в конфигурации ----------------------------------------------------------------------


def test_rules_are_versioned_files():
    rules = load_rules(rules_settings.SCORING_RULESET)
    path = rules_settings.RULES_DIR / "scoring-v1.toml"
    assert (RULESET.version, RULESET.sha256) == ("scoring-v1", hashlib.sha256(path.read_bytes()).hexdigest())
    assert tuple(factor.code for factor in RULESET.factors) == FACTOR_CODES
    assert rules.sha256 == RULESET.sha256
    assert POLICY.version == "credit-policy-v1" and set(POLICY.approval_chance) == {"A", "B", "C", "D", "E"}


def test_broken_rules_are_rejected_at_load():
    data = load_rules(rules_settings.SCORING_RULESET).data
    unknown = copy.deepcopy(data)
    unknown["factors"][0]["code"] = "zodiac_sign"
    with pytest.raises(ValueError, match="неизвестный фактор"):
        parse_ruleset(unknown, "x")
    unordered = copy.deepcopy(data)
    unordered["factors"][0]["bands"].reverse()
    with pytest.raises(ValueError, match="полосы"):
        parse_ruleset(unordered, "x")


# --- Скоринг ---------------------------------------------------------------------------------------


def test_each_factor_explains_its_points():
    result = card()
    assert (result.score, result.grade) == (890, "A")
    business_age = next(f for f in result.factors if f.code == "business_age")
    assert (business_age.points, business_age.impact, business_age.value_text) == (
        100,
        "positive",
        "100 мес.",
    )
    assert business_age.hint is None, "совет — только если фактор снизил оценку"


def test_band_boundaries_are_strict():
    def points(age: int) -> int:
        return next(f.points for f in card(GOOD | {"business_age": age}).factors if f.code == "business_age")

    assert (points(11), points(12), points(23), points(24)) == (-120, -40, -40, 30)


def test_missing_data_has_its_own_points():
    result = card({}, is_partial=True)
    assert result.is_partial
    history = next(f for f in result.factors if f.code == "credit_history")
    assert (history.value, history.value_text, history.points) == (None, "нет данных", -40)
    assert history.hint, "нет данных и это снижает оценку — клиенту объясняют, что сделать"


def test_score_is_clipped_and_graded():
    worst = card(
        GOOD | {"credit_history": 400, "current_overdue": 100, "profitability": -50, "tax_discipline": 10**6}
    )
    assert (worst.score, worst.grade) == (0, "E")
    assert card(GRADE_D).grade == "D" and card(GRADE_E).grade == "E"
    negative = [f.points for f in card(GRADE_E).negative()]
    assert negative == sorted(negative), "сначала — самые весомые минусы"


def test_factor_values_from_facts():
    six = (100, 100, 100, 120, 120, 120)
    values = factor_values(
        ScoringFacts(
            business_age_months=40,
            monthly_revenues=six,
            monthly_profits=(10,) * 6,
            annual_revenue=1_200_000,
            declared_debt=0,
            declared_monthly_payment=5_000,
            bureau_outstanding=300_000,
            bureau_monthly_payment=20_000,
        )
    )
    assert values["revenue_trend"] == 20.0
    assert values["profitability"] == round(60 / 660 * 100, 1)
    assert values["debt_burden"] == 20.0, "платёж — по бюро, а не со слов клиента"
    assert values["debt_discrepancy"] == 100.0, "клиент указал ноль, а в бюро долг есть"
    assert factor_values(ScoringFacts(monthly_revenues=six[:5]))["revenue_trend"] is None


# --- Кредитная политика ----------------------------------------------------------------------------


def test_approved_on_requested_terms():
    decision = decide(POLICY, product(), 5_000_000, 24, card(), facts())
    assert decision.outcome == DecisionOutcome.APPROVED
    offer = decision.offer
    assert (offer.amount, offer.term_months, offer.rate) == (5_000_000, 24, 18.0), "класс A — нижняя ставка"
    assert offer.monthly_payment == annuity_payment(5_000_000, 18.0, 24)
    assert decision.reasons[-1].code == "affordable"


def test_longer_term_when_payment_is_too_high():
    decision = decide(POLICY, product(), 2_000_000, 12, card(), facts(**revenue(12_000_000, 300_000)))
    assert decision.outcome == DecisionOutcome.APPROVED_WITH_CHANGES
    assert decision.reasons[0].code == "term_extended"
    assert (decision.offer.amount, decision.offer.term_months) == (2_000_000, 15)


def test_reduced_amount_when_revenue_limits_it():
    decision = decide(POLICY, product(), 9_000_000, 36, card(), facts(**revenue(12_000_000)))
    assert decision.outcome == DecisionOutcome.APPROVED_WITH_CHANGES
    assert decision.offer.amount == 6_000_000 and decision.offer.amount % POLICY.amount_step == 0
    assert "50% годовой выручки" in decision.reasons[0].text


def test_too_large_is_rejected_with_feasible_amount():
    decision = decide(POLICY, product(), 9_000_000, 36, card(), facts(**revenue(2_000_000)))
    assert decision.outcome == DecisionOutcome.REJECTED and decision.offer is None
    assert decision.reasons[0].code == "too_large"
    assert decision.hints[0] == "Подайте заявку на сумму до 1 000 000 ₽ — её бизнес сможет обслуживать"


def test_stop_factors_reject_regardless_of_score():
    decision = decide(
        POLICY, product(), 5_000_000, 24, card(), facts(current_overdue_days=90, tax_arrears=400_000)
    )
    assert decision.outcome == DecisionOutcome.REJECTED
    assert [reason.code for reason in decision.reasons] == ["current_overdue", "tax_arrears"]
    decision = decide(
        POLICY,
        product(),
        5_000_000,
        24,
        card(),
        facts(registry_status="liquidating", registry_status_title="В ликвидации"),
    )
    assert "«В ликвидации»" in decision.reasons[0].text


def test_partial_data_asks_for_statements():
    decision = decide(POLICY, product(), 5_000_000, 24, card(is_partial=True), facts())
    assert decision.outcome == DecisionOutcome.NEEDS_INFO
    assert decision.info_items[0]["code"] == "financial_statement"
    with_statements = facts(has_financial_statements=True)
    assert (
        decide(POLICY, product(), 5_000_000, 24, card(is_partial=True), with_statements).outcome == "approved"
    )


def test_manual_review_triggers_carry_policy_proposal():
    decision = decide(POLICY, product(), 5_000_000, 24, card(GRADE_D), facts())
    assert decision.outcome == DecisionOutcome.MANUAL_REVIEW
    assert [reason.code for reason in decision.reasons] == ["manual_grade"]
    assert decision.proposal is not None and decision.proposal.rate == 24.0, "класс D — верхняя ставка"

    big = decide(POLICY, product(), 40_000_000, 24, card(), facts())
    assert [reason.code for reason in big.reasons] == ["manual_amount"]
    mismatch = decide(POLICY, product(), 5_000_000, 24, card(GRADE_E), facts(debt_discrepancy_pct=50.0))
    assert mismatch.outcome == DecisionOutcome.MANUAL_REVIEW, "расхождение с бюро — уточнит менеджер"


def test_high_risk_rejected_with_limited_hints():
    decision = decide(POLICY, product(), 5_000_000, 24, card(GRADE_E), facts())
    assert (decision.outcome, decision.reasons[0].code) == (DecisionOutcome.REJECTED, "high_risk")
    assert 1 <= len(decision.hints) <= POLICY.max_hints
    worst = card(GRADE_E).negative()[0]
    assert decision.hints[0] == worst.hint, "первым — совет по самому весомому фактору"
