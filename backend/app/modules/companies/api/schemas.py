import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.companies.application.services import CompanyAccess
from app.modules.companies.domain.constants import (
    COMPANY_LEGAL_FORMS,
    MEMBER_ROLE_TITLES,
    CompanyPermission,
    LegalForm,
    MemberRole,
)
from app.modules.companies.domain.rules import business_age_months
from app.modules.companies.domain.values import FinanceSummary, RegistryLookup

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Inn = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{10}(\d{2})?$")]
Money = Annotated[int, Field(ge=0, le=100_000_000_000)]


def _company_legal_form(value: LegalForm | None) -> LegalForm | None:
    if value is not None and value not in COMPANY_LEGAL_FORMS:
        raise ValueError("компания — только ИП (ip) или ООО (ooo)")
    return value


class _Financials(CustomModel):
    employees_count: int | None = Field(default=None, ge=0, le=100_000, description="Сколько сотрудников")
    existing_debt: Money | None = Field(default=None, description="Остаток долга по кредитам и лизингу, ₽")
    monthly_debt_payment: Money | None = Field(default=None, description="Платежи по ним в месяц, ₽")
    declared_annual_revenue: Money | None = Field(
        default=None, description="Выручка за последний год, ₽ — если банк ещё не знает её по месяцам"
    )


class CompanyCreate(_Financials):
    """С ИНН остальное подставится из реестров; без ИНН — укажите форму, название и вид деятельности."""

    inn: Inn | None = Field(default=None, examples=["0049248490"], description="10 цифр у ООО, 12 у ИП")
    legal_form: LegalForm | None = Field(default=None, description="ip — ИП, ooo — ООО")
    name: Name | None = Field(default=None, examples=["Кофейня «Зерно»"], description="Название или имя ИП")
    activity: Name | None = Field(
        default=None, examples=["Общественное питание"], description="Вид деятельности"
    )

    _check_legal_form = field_validator("legal_form")(_company_legal_form)

    @model_validator(mode="after")
    def _manual_needs_basics(self) -> "CompanyCreate":
        if not self.inn:
            missing = [field for field in ("legal_form", "name", "activity") if getattr(self, field) is None]
            if missing:
                raise ValueError(f"без ИНН укажите: {', '.join(missing)}")
        return self


class CompanyUpdate(_Financials):
    inn: Inn | None = Field(default=None, description="Можно указать один раз — если ИНН ещё не задан")
    legal_form: LegalForm | None = None
    name: Name | None = None
    activity: Name | None = None

    _check_legal_form = field_validator("legal_form")(_company_legal_form)


class Membership(CustomModel):
    role: MemberRole
    role_title: str
    can_submit: bool = Field(description="Есть ли полномочие отправлять заявки в банк")
    permissions: list[CompanyPermission] = Field(description="Что пользователь может делать в этой компании")


class CompanyRead(CustomModel):
    id: uuid.UUID
    slug: str = Field(description="То же, что id, строкой: фронтенд адресует компанию по slug")
    legal_form: LegalForm = Field(description="ip — ИП, ooo — ООО")
    name: str
    activity: str
    inn: str | None
    ogrn: str | None
    registration_date: date | None
    business_age_months: int | None = Field(description="Стаж бизнеса; null — дата регистрации неизвестна")
    okved: str | None
    employees_count: int | None
    existing_debt: int | None
    monthly_debt_payment: int | None
    declared_annual_revenue: int | None
    created_at: UtcDatetime
    membership: Membership = Field(description="Роль и права текущего пользователя")

    @classmethod
    def of(cls, access: CompanyAccess) -> "CompanyRead":
        company, member = access.company, access.membership
        return cls.model_validate(
            {
                **{field: getattr(company, field) for field in cls.model_fields if hasattr(company, field)},
                "slug": str(company.id),
                "business_age_months": business_age_months(
                    company.registration_date, datetime.now(UTC).date()
                ),
                "membership": Membership(
                    role=member.role,
                    role_title=MEMBER_ROLE_TITLES[member.role],
                    can_submit=member.can_submit,
                    permissions=sorted(member.permissions),
                ),
            }
        )


class CompanyLookup(RegistryLookup):
    """Сведения реестров по ИНН — для формы «Добавить компанию»."""


class CompanyFinances(FinanceSummary):
    """Выручка, прибыль и ПМкМ за 6 месяцев и стратегия по ПМкМ."""
