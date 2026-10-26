from typing import Annotated

from fastapi import APIRouter, Query, status

from app.core.database import CoreDb
from app.modules.companies.api.dependencies import DeletableCompany, EditableCompany, MemberCompany, Sources
from app.modules.companies.api.schemas import (
    CompanyCreate,
    CompanyFinances,
    CompanyLookup,
    CompanyRead,
    CompanyUpdate,
)
from app.modules.companies.application import services
from app.modules.identity.api.dependencies import ClientUser, CurrentUser

router = APIRouter(prefix="/companies", tags=["Компании"])


@router.get("", response_model=list[CompanyRead], summary="Мои компании")
async def list_companies(user: CurrentUser, session: CoreDb):
    """Компании, где пользователь — участник, с его ролью и правами в каждой. Чужих в списке нет."""
    return [CompanyRead.of(access) for access in await services.list_companies(session, user.id)]


# Объявлена раньше /{company_id}: иначе «lookup» разбирался бы как идентификатор компании
@router.get("/lookup", response_model=CompanyLookup)
async def lookup_company(
    inn: Annotated[str, Query(pattern=r"^\d{10}(\d{2})?$", description="ИНН: 10 цифр у ООО, 12 у ИП")],
    _: CurrentUser,
    session: CoreDb,
    sources: Sources,
):
    """Что знают о компании ЕГРЮЛ/ЕГРИП и ФНС по ИНН: название, форма, стаж, ОКВЭД, выручка,
    численность и предупреждения. Форма «Добавить компанию» заполняется сама."""
    return await services.lookup(session, sources, inn)


@router.post("", response_model=CompanyRead, status_code=status.HTTP_201_CREATED)
async def create_company(data: CompanyCreate, user: ClientUser, session: CoreDb, sources: Sources):
    """Добавить компанию. С ИНН реквизиты и данные подставятся из реестров; текущий пользователь
    становится собственником."""
    company = await services.create_company(session, user.id, sources, data.model_dump())
    return CompanyRead.of(await services.get_access(session, company.id, user.id))


@router.get("/{company_id}", response_model=CompanyRead)
async def get_company(access: MemberCompany):
    """Компания с ролью и правами текущего пользователя в ней."""
    return CompanyRead.of(access)


@router.patch("/{company_id}", response_model=CompanyRead)
async def update_company(
    data: CompanyUpdate, access: EditableCompany, user: CurrentUser, session: CoreDb, sources: Sources
):
    """Изменить переданные поля: название, вид деятельности, численность, долги, выручку; ИНН —
    если его ещё нет. Нужны права на профиль (собственник или бухгалтер)."""
    company = await services.update_company(
        session, access.company, user.id, data.model_dump(exclude_unset=True), sources, access.membership.role
    )
    return CompanyRead.of(services.CompanyAccess(company, access.membership))


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_company(access: DeletableCompany, user: CurrentUser, session: CoreDb):
    """Удалить компанию вместе с показателями и консультациями о ней — только собственник.
    Компанию с кредитными заявками удалить нельзя (409 company_has_applications)."""
    await services.delete_company(session, access.company, user.id, access.membership.role)


@router.get("/{company_id}/finances", response_model=CompanyFinances)
async def get_finances(access: MemberCompany, session: CoreDb):
    """Выручка, прибыль и ПМкМ за последние 6 месяцев и стратегия по ПМкМ (бейдж «По ПМкМ»)."""
    return await services.get_finances(session, access.company)
