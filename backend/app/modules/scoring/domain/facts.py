"""Факты о заёмщике → значения факторов модели. Отдельно от правил: правила меняются
в конфигурации, а способ посчитать «динамику выручки» или «долговую нагрузку» — здесь, с тестами."""

from dataclasses import dataclass, field
from statistics import fmean


@dataclass(frozen=True)
class ScoringFacts:
    """Что известно о заёмщике: из профиля на момент отправки, ФНС и бюро кредитных историй.
    None — сведений нет (источник не ответил или данных не было)."""

    business_age_months: int | None = None
    monthly_revenues: tuple[int, ...] = field(default_factory=tuple)  # от старого месяца к новому
    monthly_profits: tuple[int, ...] = field(default_factory=tuple)
    annual_revenue: int = 0
    declared_debt: int | None = None
    declared_monthly_payment: int | None = None
    tax_revenue: int | None = None
    tax_expenses: int | None = None
    tax_arrears: int | None = None
    tax_flags: int | None = None  # сколько отметок ФНС о недостоверности
    bureau_outstanding: int | None = None
    bureau_monthly_payment: int | None = None
    worst_overdue_days: int | None = None
    current_overdue_days: int | None = None
    inquiries_30d: int | None = None

    @property
    def monthly_revenue(self) -> float:
        """Выручка в месяц: по профилю, а если его нет — по данным ФНС."""
        if self.annual_revenue:
            return self.annual_revenue / 12
        return (self.tax_revenue or 0) / 12

    @property
    def monthly_debt_payment(self) -> int | None:
        """Платежи по текущим долгам: по бюро, а если оно не ответило — со слов клиента."""
        return (
            self.bureau_monthly_payment
            if self.bureau_monthly_payment is not None
            else self.declared_monthly_payment
        )


def _revenue_trend(revenues: tuple[int, ...]) -> float | None:
    """Последние 3 месяца против трёх предыдущих, %."""
    if len(revenues) < 6:
        return None
    before, after = fmean(revenues[-6:-3]), fmean(revenues[-3:])
    return round((after - before) / before * 100, 1) if before else None


def _profitability(facts: ScoringFacts) -> float | None:
    if facts.monthly_revenues and sum(facts.monthly_revenues) > 0:
        return round(sum(facts.monthly_profits) / sum(facts.monthly_revenues) * 100, 1)
    if facts.tax_revenue:
        return round((facts.tax_revenue - (facts.tax_expenses or 0)) / facts.tax_revenue * 100, 1)
    return None


def _debt_burden(facts: ScoringFacts) -> float | None:
    payment = facts.monthly_debt_payment
    if payment is None:
        return None
    if not facts.monthly_revenue:
        return 0.0 if payment == 0 else 999.0
    return round(payment / facts.monthly_revenue * 100, 1)


def _debt_discrepancy(facts: ScoringFacts) -> float | None:
    """На сколько % долгов в бюро больше, чем указал клиент."""
    if facts.bureau_outstanding is None or facts.declared_debt is None:
        return None
    if facts.declared_debt == 0:
        return 100.0 if facts.bureau_outstanding > 0 else 0.0
    return round(max(0, facts.bureau_outstanding - facts.declared_debt) / facts.declared_debt * 100, 1)


def factor_values(facts: ScoringFacts) -> dict[str, float | None]:
    return {
        "business_age": facts.business_age_months,
        "revenue_trend": _revenue_trend(facts.monthly_revenues),
        "profitability": _profitability(facts),
        "debt_burden": _debt_burden(facts),
        "credit_history": facts.worst_overdue_days,
        "current_overdue": facts.current_overdue_days,
        "credit_inquiries": facts.inquiries_30d,
        "tax_discipline": facts.tax_arrears,
        "reliability": facts.tax_flags,
        "debt_discrepancy": _debt_discrepancy(facts),
    }
