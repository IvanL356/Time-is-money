"""Значения модуля companies, которыми он делится с другими модулями (подбор, консультации)."""

import uuid
from datetime import date

from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.companies.domain.constants import (
    BusinessSize,
    CompanyPermission,
    LegalForm,
    MemberRole,
    Strategy,
)


class Membership(CustomModel):
    """Кто пользователь в компании и что ему можно — для проверок в других модулях (заявки)."""

    company_id: uuid.UUID
    user_id: uuid.UUID
    role: MemberRole
    can_submit: bool
    permissions: frozenset[CompanyPermission]

    def can(self, permission: CompanyPermission) -> bool:
        return permission in self.permissions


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
    """Компания вместе с показателями — для подбора кредита, заявки и ИИ-консультации."""

    id: uuid.UUID
    name: str
    legal_form: LegalForm
    activity: str
    annual_revenue: int  # ₽ за последние 12 месяцев; если данных меньше — в пересчёте на год
    revenue_source: str = "finances"  # finances — по месяцам; declared — со слов клиента; none — нет данных
    business_size: BusinessSize
    finances: list[FinanceMonth]  # последние 6 месяцев, от старого к новому
    recommended_strategy: Strategy | None
    inn: str | None = None
    ogrn: str | None = None
    registration_date: date | None = None
    business_age_months: int | None = None  # стаж; None — дата регистрации неизвестна
    okved: str | None = None
    employees_count: int | None = None
    existing_debt: int | None = None  # долг со слов клиента, ₽
    monthly_debt_payment: int | None = None


class RegistryLookup(CustomModel):
    """Что знают о компании реестры по ИНН — чтобы клиент не вводил это вручную."""

    inn: str
    ogrn: str
    legal_form: LegalForm
    name: str = Field(description="Краткое название — им компания будет в кабинете")
    full_name: str
    status: str = Field(description="active, liquidating, liquidated, bankruptcy")
    status_title: str
    is_active: bool
    registration_date: date
    business_age_months: int
    okved: str
    okved_title: str
    activity: str = Field(description="Вид деятельности словами — по основному ОКВЭД")
    address: str
    head_name: str
    head_position: str
    revenue_last_year: int | None = Field(description="Доходы за прошлый год по данным ФНС, ₽")
    revenue_year: int | None
    employees_count: int | None = Field(description="Среднесписочная численность по данным ФНС")
    sme_category: str | None = Field(description="Категория в реестре МСП: micro, small, medium")
    already_in_bank: bool = Field(description="Компания уже обслуживается — её добавляет собственник")
    warnings: list[str] = Field(description="Что важно знать до заявки — простым языком")
