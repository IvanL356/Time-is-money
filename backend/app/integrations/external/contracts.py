"""Ответы внешних источников, как их понимает бэкенд. Описаны здесь, а не взяты из mocks/:
граница — HTTP-контракт (docs/MOCKS.md). Лишние поля в ответе не мешают — источник может их
добавить, не ломая банк."""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel


class Source(StrEnum):
    REGISTRY = "registry"
    TRANSPARENT_BUSINESS = "transparent_business"
    CREDIT_BUREAU = "credit_bureau"


SOURCE_TITLES = {
    Source.REGISTRY: "ЕГРЮЛ / ЕГРИП",
    Source.TRANSPARENT_BUSINESS: "ФНС «Прозрачный бизнес»",
    Source.CREDIT_BUREAU: "Бюро кредитных историй",
}


class CodeTitle(BaseModel):
    code: str
    title: str


class RegistryAddress(BaseModel):
    region: str
    city: str
    line: str


class RegistryHead(BaseModel):
    full_name: str
    position: str


class RegistryFounder(BaseModel):
    full_name: str
    share_percent: int


class RegistryRecord(BaseModel):
    inn: str
    ogrn: str
    kind: str  # legal_entity или individual_entrepreneur
    full_name: str
    short_name: str
    status: CodeTitle
    registration_date: date
    okved: CodeTitle
    okved_additional: list[CodeTitle] = []
    address: RegistryAddress
    head: RegistryHead
    founders: list[RegistryFounder] = []
    authorized_capital: int | None = None

    @property
    def legal_form(self) -> str:
        return "ip" if self.kind == "individual_entrepreneur" else "ooo"

    @property
    def is_active(self) -> bool:
        return self.status.code == "active"


class SmeInfo(BaseModel):
    category: str
    included_since: date


class TaxFlags(BaseModel):
    mass_address: bool
    mass_head: bool
    unreliable_info: bool


class TaxProfile(BaseModel):
    inn: str
    year: int
    tax_regime: str
    sme: SmeInfo
    average_headcount: int
    revenue: int
    expenses: int
    taxes_paid: int
    tax_arrears: int
    penalties: int
    flags: TaxFlags


class CreditSummary(BaseModel):
    active_loans: int
    total_outstanding: int
    total_monthly_payment: int
    worst_overdue_days: int
    current_overdue_days: int
    current_overdue_amount: int
    inquiries_30d: int


class LoanRecord(BaseModel):
    id: str
    type: str
    lender: str
    status: str
    opened_at: date
    closed_at: date | None
    amount: int
    outstanding: int
    monthly_payment: int
    max_overdue_days: int
    current_overdue_days: int
    current_overdue_amount: int


class CreditReport(BaseModel):
    report_id: str
    inn: str
    subject_name: str
    generated_at: datetime
    summary: CreditSummary
    loans: list[LoanRecord]
