"""Шансы одобрения до подачи заявки — по тем же правилам, что и решение по заявке.

Предварительная оценка риска — балльная модель скоринга на данных профиля: стаж, динамика
выручки, рентабельность, долговая нагрузка. Бюро кредитных историй и ФНС банк запросит после
отправки, поэтому оценка неполная, а факторы без данных в объяснение не попадают. Класс риска
даёт базовый шанс (approval_chance в кредитной политике), лимиты политики — по силам ли сумма.
"""

from app.modules.decisions.domain.policy import Policy, affordability
from app.modules.recommendations.domain.finance import format_rub
from app.modules.recommendations.domain.values import CompanyFeatures, ProductScore, ScoringRequest
from app.modules.scoring.domain.facts import ScoringFacts, factor_values
from app.modules.scoring.domain.model import FactorScore, Ruleset, ScoreCard, evaluate

COLLATERAL_BONUS = 0.05  # залог снижает риск банка
OVER_LIMIT_FACTOR = 0.6  # сумма выше лимита: скорее всего, банк предложит меньше или дольше


def profile_facts(company: CompanyFeatures) -> ScoringFacts:
    return ScoringFacts(
        business_age_months=company.business_age_months,
        monthly_revenues=tuple(month.revenue for month in company.finances),
        monthly_profits=tuple(month.profit for month in company.finances),
        annual_revenue=company.annual_revenue,
        declared_debt=company.existing_debt,
        declared_monthly_payment=company.monthly_debt_payment,
    )


def _text(factor: FactorScore) -> str:
    return f"{factor.explanation} ({factor.value_text})"


def _explain(card: ScoreCard) -> tuple[list[str], list[str]]:
    known = [factor for factor in card.factors if factor.value is not None]
    reasons = [_text(f) for f in sorted(known, key=lambda f: -f.points) if f.points > 0][:3]
    warnings = [_text(f) for f in sorted(known, key=lambda f: f.points) if f.points < 0][:3]
    return reasons, warnings


class RuleBasedScorer:
    name = "rule_based_v1"

    def __init__(self, ruleset: Ruleset, policy: Policy) -> None:
        self.ruleset, self.policy = ruleset, policy

    async def score(self, request: ScoringRequest) -> list[ProductScore]:
        company, loan = request.company, request.loan
        facts = profile_facts(company)
        # Оценка компании одна для всех продуктов
        card = evaluate(self.ruleset, factor_values(facts), is_partial=True)
        reasons, warnings = _explain(card)
        chance = self.policy.approval_chance[card.grade]
        if loan.has_collateral:
            chance += COLLATERAL_BONUS

        scores = []
        for product in request.products:
            product_reasons, product_warnings, probability = list(reasons), list(warnings), chance
            limits = affordability(
                self.policy,
                card.grade,
                product.rate_from,
                product.rate_to,
                annual_revenue=facts.annual_revenue,
                monthly_revenue=facts.monthly_revenue,
                existing_payment=facts.monthly_debt_payment or 0,
                term=loan.term_months,
            )
            if loan.amount > limits.amount:
                probability *= OVER_LIMIT_FACTOR
                limit = limits.amount // self.policy.amount_step * self.policy.amount_step
                product_warnings.insert(
                    0,
                    f"Сумма выше, чем бизнес может обслуживать: банк, скорее всего, предложит до "
                    f"{format_rub(limit)} или срок дольше"
                    if limit > 0
                    else "Платёж по такому кредиту бизнесу сейчас не по силам",
                )
            if loan.has_collateral and product.requires_collateral:
                product_reasons.append("Есть залог, который требует продукт")
            scores.append(
                ProductScore(
                    product_id=product.product_id,
                    approval_probability=round(min(max(probability, 0.05), 0.95), 2),
                    reasons=product_reasons,
                    warnings=product_warnings,
                )
            )
        return scores
