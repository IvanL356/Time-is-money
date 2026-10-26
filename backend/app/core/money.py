"""Денежная арифметика, общая для модулей: аннуитетный платёж и сумма для людей.

В ядре, а не в одном из модулей: её используют и подбор, и кредитная логика, и экраны заявки —
так модули не зависят друг от друга ради двух формул."""


def format_rub(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def format_rate(rate: float) -> str:
    """Ставка для людей: 23,75 %, 18 %."""
    return f"{rate:g}".replace(".", ",") + " %"


def annuity_payment(amount: int, annual_rate: float, term_months: int) -> int:
    monthly_rate = annual_rate / 12 / 100
    if monthly_rate == 0:
        return round(amount / term_months)
    return round(amount * monthly_rate / (1 - (1 + monthly_rate) ** -term_months))
