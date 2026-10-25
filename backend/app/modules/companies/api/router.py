from fastapi import APIRouter

from app.core.database import CoreDb
from app.modules.companies.api.dependencies import CompanyByRef
from app.modules.companies.api.schemas import CompanyFinances, CompanyRead
from app.modules.companies.application import services

router = APIRouter(prefix="/companies", tags=["Компании"])


@router.get("", response_model=list[CompanyRead])
async def list_companies(session: CoreDb):
    """Компании кабинета по алфавиту. Открыто без входа: данные демонстрационные и общие."""
    return await services.list_companies(session)


@router.get("/{company_ref}", response_model=CompanyRead)
async def get_company(company: CompanyByRef):
    """Одна компания — по id или по коду (`cafe`)."""
    return company


@router.get("/{company_ref}/finances", response_model=CompanyFinances)
async def get_finances(company: CompanyByRef, session: CoreDb):
    """Выручка, прибыль и ПМкМ за последние 6 месяцев и стратегия по ПМкМ (бейдж «По ПМкМ»)."""
    return await services.get_finances(session, company)
