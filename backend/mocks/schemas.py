"""Контракты ответов мок-сервисов. Упрощены относительно настоящих сервисов, но сохраняют
то, ради чего банк к ним обращается (docs/MOCKS.md). Бэкенд разбирает ответы своими
моделями и этот модуль не импортирует — граница проходит по HTTP."""

from datetime import date, datetime

from pydantic import BaseModel, Field


class Error(BaseModel):
    code: str
    detail: str


# --- ЕГРЮЛ / ЕГРИП ---------------------------------------------------------------------


class Status(BaseModel):
    code: str = Field(description="active, liquidating, liquidated, bankruptcy")
    title: str


class Okved(BaseModel):
    code: str
    title: str


class Address(BaseModel):
    region: str
    city: str
    line: str


class Head(BaseModel):
    full_name: str
    position: str


class Founder(BaseModel):
    full_name: str
    share_percent: int


class RegistryRecord(BaseModel):
    """Выписка из ЕГРЮЛ (ООО) или ЕГРИП (ИП)."""

    inn: str
    ogrn: str = Field(description="ОГРН у юрлица, ОГРНИП у ИП")
    kind: str = Field(description="legal_entity или individual_entrepreneur")
    full_name: str
    short_name: str
    status: Status
    registration_date: date
    okved: Okved = Field(description="Основной вид деятельности")
    okved_additional: list[Okved]
    address: Address
    head: Head = Field(description="Руководитель ООО или сам предприниматель")
    founders: list[Founder] = Field(description="Учредители ООО; у ИП — пусто")
    authorized_capital: int | None = Field(description="Уставный капитал ООО, ₽")
    data_as_of: date


# --- ФНС «Прозрачный бизнес» -----------------------------------------------------------


class SmeInfo(BaseModel):
    category: str = Field(description="Категория в реестре МСП: micro, small, medium")
    included_since: date


class TaxFlags(BaseModel):
    mass_address: bool = Field(description="Адрес массовой регистрации")
    mass_head: bool = Field(description="Массовый руководитель")
    unreliable_info: bool = Field(description="Сведения признаны недостоверными")


class TaxProfile(BaseModel):
    inn: str
    year: int = Field(description="Год, за который сведения о доходах и налогах")
    tax_regime: str = Field(description="usn_income, usn_income_expense, osno, patent")
    sme: SmeInfo
    average_headcount: int
    revenue: int = Field(description="Доходы за год, ₽")
    expenses: int = Field(description="Расходы за год, ₽")
    taxes_paid: int
    tax_arrears: int = Field(description="Недоимка по налогам, ₽")
    penalties: int = Field(description="Пени и штрафы, ₽")
    flags: TaxFlags
    data_as_of: date


# --- Бюро кредитных историй --------------------------------------------------------------


class Consent(BaseModel):
    given: bool = Field(description="Согласие заёмщика на запрос кредитной истории")
    given_at: datetime
    purpose: str = Field(default="credit_application", examples=["credit_application"])


class CreditReportRequest(BaseModel):
    inn: str = Field(examples=["0003010712"])
    consent: Consent


class LoanRecord(BaseModel):
    id: str
    type: str = Field(description="loan, credit_line, overdraft, leasing, card")
    lender: str
    status: str = Field(description="active или closed")
    opened_at: date
    closed_at: date | None
    amount: int
    outstanding: int
    monthly_payment: int
    max_overdue_days: int = Field(description="Худшая просрочка за всё время")
    current_overdue_days: int
    current_overdue_amount: int


class CreditSummary(BaseModel):
    active_loans: int
    total_outstanding: int
    total_monthly_payment: int
    worst_overdue_days: int
    current_overdue_days: int
    current_overdue_amount: int
    inquiries_30d: int = Field(description="Запросов кредитной истории за 30 дней")


class CreditReport(BaseModel):
    report_id: str
    inn: str
    subject_name: str
    generated_at: datetime
    summary: CreditSummary
    loans: list[LoanRecord]


# --- Управление сбоями -------------------------------------------------------------------


class FaultChanges(BaseModel):
    latency_ms: int | None = Field(default=None, ge=0)
    jitter_ms: int | None = Field(default=None, ge=0)
    error_rate: float | None = Field(default=None, ge=0, le=1)
    timeout_rate: float | None = Field(default=None, ge=0, le=1)
    timeout_delay_ms: int | None = Field(default=None, ge=0)


class BehaviorChange(BaseModel):
    source: str = Field(description="registry, transparent_business, credit_bureau")
    behavior: str | None = Field(description="unavailable, timeout, invalid; null — как обычно")
