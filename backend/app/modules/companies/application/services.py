"""Сценарии модуля companies. Это и публичный фасад модуля: подбор и консультации получают
компанию только через get_company / get_profile."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.companies.domain.constants import FINANCE_MONTHS, YEAR_MONTHS, business_size_by_revenue
from app.modules.companies.domain.errors import CompanyNotFound
from app.modules.companies.domain.rules import estimate_annual_revenue, recommend_strategy
from app.modules.companies.domain.values import CompanyProfile, FinanceMonth, FinanceSummary
from app.modules.companies.infrastructure import repository
from app.modules.companies.infrastructure.models import Company


async def list_companies(session: AsyncSession) -> list[Company]:
    return await repository.list_all(session)


async def get_company(session: AsyncSession, company_ref: str | uuid.UUID) -> Company:
    """Компания по id или по короткому коду (slug): фронтенд выбирает её кодом — cafe, build, shop."""
    company = None
    if isinstance(company_ref, uuid.UUID):
        company = await repository.get_by_id(session, company_ref)
    else:
        try:
            company = await repository.get_by_id(session, uuid.UUID(company_ref))
        except ValueError:
            company = await repository.get_by_slug(session, company_ref.strip().lower())
    if company is None:
        raise CompanyNotFound()
    return company


async def get_finances(session: AsyncSession, company: Company) -> FinanceSummary:
    finances = await _finances(session, company.id, FINANCE_MONTHS)
    return FinanceSummary(
        company_id=company.id,
        months=finances,
        pmkm=finances[-1].pmkm if finances else None,
        recommended_strategy=recommend_strategy(finances),
    )


async def get_profile(session: AsyncSession, company_ref: str | uuid.UUID) -> CompanyProfile:
    """Профиль компании для других модулей: показатели, годовая выручка, стратегия по ПМкМ."""
    return await build_profile(session, await get_company(session, company_ref))


async def build_profile(session: AsyncSession, company: Company) -> CompanyProfile:
    year = await _finances(session, company.id, YEAR_MONTHS)
    recent = year[-FINANCE_MONTHS:]
    annual_revenue = estimate_annual_revenue(year)
    return CompanyProfile(
        id=company.id,
        slug=company.slug,
        name=company.name,
        legal_form=company.legal_form,
        activity=company.activity,
        business_age_months=company.business_age_months,
        annual_revenue=annual_revenue,
        business_size=business_size_by_revenue(annual_revenue),
        finances=recent,
        recommended_strategy=recommend_strategy(recent),
    )


async def _finances(session: AsyncSession, company_id: uuid.UUID, months: int) -> list[FinanceMonth]:
    return [
        FinanceMonth.model_validate(row)
        for row in await repository.list_finances(session, company_id, months)
    ]
