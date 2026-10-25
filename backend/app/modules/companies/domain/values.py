"""Значения модуля companies, которыми он делится с другими модулями (подбор, консультации)."""

import uuid
from datetime import date

from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.companies.domain.constants import BusinessSize, LegalForm, Strategy


class FinanceMonth(CustomModel):
    month: date = Field(examples=["2026-09-01"], description="Месяц — его первое число")
    revenue: int = Field(description="Выручка за месяц, ₽")
    profit: int = Field(description="Прибыль за месяц, ₽; убыток — отрицательное число")
    pmkm: float | None = Field(
        description="ПМкМ (прибыль месяц к месяцу): изменение прибыли к прошлому месяцу, %; "
        "null — посчитать не из чего"
    )


class FinanceSummary(CustomModel):
    company_id: uuid.UUID
    months: list[FinanceMonth] = Field(description="Последние 6 месяцев с данными, от старого к новому")
    pmkm: float | None = Field(description="ПМкМ последнего месяца — для заголовка дашборда")
    recommended_strategy: Strategy | None = Field(
        description="Стратегия по ПМкМ — для бейджа «По ПМкМ»; null — меньше 3 месяцев с ПМкМ"
    )


class CompanyProfile(CustomModel):
    """Компания вместе с показателями — для подбора кредита и ИИ-консультации."""

    id: uuid.UUID
    slug: str
    name: str
    legal_form: LegalForm
    activity: str
    business_age_months: int | None  # стаж бизнеса; None — Data его не передала
    annual_revenue: int  # ₽ за последние 12 месяцев; если данных меньше — в пересчёте на год
    business_size: BusinessSize
    finances: list[FinanceMonth]  # последние 6 месяцев, от старого к новому
    recommended_strategy: Strategy | None
