"""Встроенная оценка шансов одобрения — простые правила, работают без ИИ-модели."""

from app.modules.companies.domain.constants import Strategy
from app.modules.recommendations.domain.values import ProductScore, ScoringRequest


class RuleBasedScorer:
    name = "rule_based_v0"

    async def score(self, request: ScoringRequest) -> list[ProductScore]:
        company, loan = request.company, request.loan
        # Факторы компании и суммы одинаковы для всех продуктов — считаем один раз
        probability = 0.55
        reasons: list[str] = []
        warnings: list[str] = []

        if profits := [month.profit for month in company.finances]:
            if sum(profits) > 0:
                probability += 0.08
                reasons.append("Бизнес прибыльный")
            else:
                probability -= 0.15
                warnings.append("За последние месяцы у бизнеса убыток")

        if company.recommended_strategy == Strategy.GROWTH:
            probability += 0.07
            reasons.append("Прибыль стабильно растёт месяц к месяцу")
        elif company.recommended_strategy == Strategy.PROFITABILITY:
            probability -= 0.10
            warnings.append("Прибыль снижается месяц к месяцу")

        if company.annual_revenue:
            load = loan.amount / company.annual_revenue
            if load <= 0.1:
                probability += 0.15
                reasons.append("Сумма небольшая относительно выручки")
            elif load <= 0.3:
                probability += 0.05
            elif load > 0.5:
                probability -= 0.20
                warnings.append("Сумма больше половины годовой выручки — высокая долговая нагрузка")
        else:
            # Выручка неизвестна или нулевая: долговую нагрузку не оценить — шансы ниже
            probability -= 0.05

        if company.business_age_months is not None and company.business_age_months >= 36:
            probability += 0.04
            reasons.append("Бизнес работает больше трёх лет")

        if loan.has_collateral:
            probability += 0.08

        scores = []
        for product in request.products:
            product_reasons = list(reasons)
            if loan.has_collateral and product.requires_collateral:
                product_reasons.append("Есть залог, который требует продукт")
            scores.append(
                ProductScore(
                    product_id=product.product_id,
                    approval_probability=round(min(max(probability, 0.05), 0.95), 2),
                    reasons=product_reasons,
                    warnings=list(warnings),
                )
            )
        return scores
