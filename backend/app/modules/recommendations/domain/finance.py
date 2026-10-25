"""Денежные расчёты подбора: платёж, рейтинг, форматирование сумм."""

from app.modules.catalog.domain.values import CreditProductData


def format_rub(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def annuity_payment(amount: int, annual_rate: float, term_months: int) -> int:
    monthly_rate = annual_rate / 12 / 100
    if monthly_rate == 0:
        return round(amount / term_months)
    return round(amount * monthly_rate / (1 - (1 + monthly_rate) ** -term_months))


def estimated_rate(product: CreditProductData, probability: float) -> float:
    """Чем ниже вероятность одобрения, тем ближе ставка к верхней границе продукта."""
    return round(product.rate_from + (product.rate_to - product.rate_from) * (1 - probability), 1)


def final_score(product: CreditProductData, probability: float, rate: float, purpose: str) -> float:
    """Итоговый рейтинг: 60% — шанс одобрения, 25% — дешевизна, 15% — скорость решения."""
    cost_score = 1 - min(max((rate - 8) / (35 - 8), 0), 1)
    speed_score = 1 - min(product.decision_days, 14) / 14
    purpose_bonus = 0.05 if product.purposes and product.purposes[0] == purpose else 0
    return round(0.6 * probability + 0.25 * cost_score + 0.15 * speed_score + purpose_bonus, 3)
