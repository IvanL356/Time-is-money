"""Сценарии модуля companies. Это и публичный фасад модуля: подбор, консультации и заявки
получают компанию только через get_company / get_membership / get_profile — с проверкой,
что пользователь участник компании."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.external.client import ExternalSources
from app.integrations.external.contracts import RegistryRecord, TaxProfile
from app.integrations.external.errors import SourceError, SourceNotFound
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.companies.domain.constants import (
    FINANCE_MONTHS,
    YEAR_MONTHS,
    CompanyPermission,
    LegalForm,
    MemberRole,
    business_size_by_revenue,
)
from app.modules.companies.domain.errors import (
    CompanyHasApplications,
    CompanyInnTaken,
    CompanyLegalFormLocked,
    CompanyNameTaken,
    CompanyNotFound,
    CompanyNotInRegistry,
    CompanyPermissionDenied,
    InvalidInn,
    RegistryUnavailable,
)
from app.modules.companies.domain.permissions import member_permissions
from app.modules.companies.domain.registry import inn_problem, legal_form_by_inn
from app.modules.companies.domain.rules import (
    business_age_months,
    estimate_annual_revenue,
    recommend_strategy,
    short_activity,
)
from app.modules.companies.domain.values import (
    CompanyProfile,
    FinanceMonth,
    FinanceSummary,
    Membership,
    RegistryLookup,
)
from app.modules.companies.infrastructure import repository
from app.modules.companies.infrastructure.models import Company, CompanyMember


@dataclass(frozen=True)
class CompanyAccess:
    """Компания и права текущего пользователя в ней — для ответа API и проверок."""

    company: Company
    membership: Membership


def today():
    return datetime.now(UTC).date()


async def list_companies(session: AsyncSession, user_id: uuid.UUID) -> list[CompanyAccess]:
    """Компании, где пользователь — участник (в любой роли), с его правами в каждой."""
    return [
        CompanyAccess(company, _membership(member))
        for company, member in await repository.list_for_member(session, user_id)
    ]


async def get_membership(session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    """Роль и права пользователя в компании. Не участник — CompanyNotFound, как и для
    несуществующей компании: чужой не узнаёт, что компания есть."""
    _company, member = await _member_or_not_found(session, company_id, user_id)
    return _membership(member)


async def get_access(
    session: AsyncSession,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    permission: CompanyPermission = CompanyPermission.VIEW,
) -> CompanyAccess:
    """Компания, если у пользователя есть нужное право. Не участник — CompanyNotFound (404),
    участник без права — CompanyPermissionDenied (403)."""
    company, member = await _member_or_not_found(session, company_id, user_id)
    membership = _membership(member)
    if not membership.can(permission):
        raise CompanyPermissionDenied()
    return CompanyAccess(company, membership)


async def get_company(
    session: AsyncSession,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    permission: CompanyPermission = CompanyPermission.VIEW,
) -> Company:
    return (await get_access(session, company_id, user_id, permission)).company


# --- Реестры: данные по ИНН вместо ручного ввода ---------------------------------------------


def _entry(
    action: str, company: Company, user_id: uuid.UUID | None, role: str | None, data: dict
) -> AuditEntry:
    return AuditEntry(
        actor=AuditActor.CLIENT,
        action=action,
        entity_type="company",
        entity_id=str(company.id),
        actor_user_id=user_id,
        actor_role=role,
        data=data,
    )


def _check_inn(inn: str) -> None:
    if problem := inn_problem(inn):
        raise InvalidInn(problem)


async def _registry_record(sources: ExternalSources, inn: str) -> RegistryRecord:
    try:
        record, _meta = await sources.registry(inn)
    except SourceNotFound as exc:
        raise CompanyNotInRegistry() from exc
    except SourceError as exc:
        raise RegistryUnavailable() from exc
    return record


async def _tax_profile(sources: ExternalSources, inn: str) -> TaxProfile | None:
    """Сведения ФНС — не обязательны для профиля: нет ответа — клиент введёт выручку сам."""
    try:
        profile, _meta = await sources.tax_profile(inn)
    except SourceError:
        return None
    return profile


async def lookup(session: AsyncSession, sources: ExternalSources, inn: str) -> RegistryLookup:
    """Что известно о компании по ИНН: выписка реестра и сведения ФНС — для формы профиля."""
    _check_inn(inn)
    record = await _registry_record(sources, inn)
    tax = await _tax_profile(sources, inn)
    warnings = []
    if not record.is_active:
        warnings.append(f"В реестре: «{record.status.title}» — банк не сможет выдать кредит такой компании")
    if tax is None:
        warnings.append("Сведения ФНС сейчас недоступны — выручку и численность укажите сами")
    elif tax.tax_arrears:
        warnings.append(f"По данным ФНС есть недоимка по налогам: {tax.tax_arrears:,} ₽".replace(",", " "))
    return RegistryLookup(
        inn=record.inn,
        ogrn=record.ogrn,
        legal_form=LegalForm(record.legal_form),
        name=record.short_name,
        full_name=record.full_name,
        status=record.status.code,
        status_title=record.status.title,
        is_active=record.is_active,
        registration_date=record.registration_date,
        business_age_months=business_age_months(record.registration_date, today()) or 0,
        okved=record.okved.code,
        okved_title=record.okved.title,
        activity=short_activity(record.okved.title),
        address=f"{record.address.city}, {record.address.line}",
        head_name=record.head.full_name,
        head_position=record.head.position,
        revenue_last_year=tax.revenue if tax else None,
        revenue_year=tax.year if tax else None,
        employees_count=tax.average_headcount if tax else None,
        sme_category=tax.sme.category if tax else None,
        already_in_bank=await repository.inn_exists(session, inn),
        warnings=warnings,
    )


def _apply_registry(company: Company, record: RegistryRecord) -> None:
    """Реквизиты — из реестра: они проверены государством, клиенту их вводить не нужно."""
    company.inn = record.inn
    company.ogrn = record.ogrn
    company.legal_form = LegalForm(record.legal_form)
    company.registration_date = record.registration_date
    company.okved = record.okved.code


async def create_company(
    session: AsyncSession, user_id: uuid.UUID, sources: ExternalSources | None, data: dict
) -> Company:
    """Создатель компании становится её собственником с правом подачи заявок.

    С ИНН — реквизиты, название, вид деятельности, численность и выручка подставляются из
    реестров (то, что клиент указал сам, важнее). Реестр не ответил — компанию можно завести,
    указав название и вид деятельности вручную, форма бизнеса — по длине ИНН. Без ИНН —
    только вручную (компании прошлой версии кабинета)."""
    data = {field: value for field, value in data.items() if value is not None}
    company = Company(id=uuid.uuid4())
    if inn := data.pop("inn", None):
        _check_inn(inn)
        if await repository.inn_exists(session, inn):
            raise CompanyInnTaken()
        try:
            record = await _registry_record(sources, inn)
        except RegistryUnavailable:
            if not ("name" in data and "activity" in data):
                raise
            company.inn, data["legal_form"] = inn, legal_form_by_inn(inn)
        else:
            _apply_registry(company, record)
            data.pop("legal_form", None)  # форма бизнеса — из реестра
            data.setdefault("name", record.short_name)
            data.setdefault("activity", short_activity(record.okved.title))
            if tax := await _tax_profile(sources, inn):
                data.setdefault("employees_count", tax.average_headcount)
                data.setdefault("declared_annual_revenue", tax.revenue)
    for field, value in data.items():
        setattr(company, field, value)
    if await repository.name_taken(session, user_id, company.name):
        raise CompanyNameTaken()
    owner = CompanyMember(company_id=company.id, user_id=user_id, role=MemberRole.OWNER, can_submit=True)
    repository.add(session, company, owner)
    try:
        await audit.record(
            session,
            _entry(
                "company.create",
                company,
                user_id,
                MemberRole.OWNER,
                {"inn": company.inn, "name": company.name},
            ),
        )
        await session.commit()
    except IntegrityError as exc:  # тот же ИНН завели параллельно
        await session.rollback()
        raise CompanyInnTaken() from exc
    await session.refresh(company)
    return company


async def update_company(
    session: AsyncSession,
    company: Company,
    user_id: uuid.UUID,
    changes: dict,
    sources: ExternalSources | None,
    actor_role: str | None = None,
) -> Company:
    """Меняет только переданные поля. ИНН можно указать один раз — у компаний, заведённых без
    него: тогда реквизиты подтянутся из реестра. Состав участников здесь не меняется."""
    if inn := changes.pop("inn", None):
        if company.inn and company.inn != inn:
            raise CompanyLegalFormLocked("ИНН компании уже указан — поменять его нельзя")
        if not company.inn:
            _check_inn(inn)
            if await repository.inn_exists(session, inn, exclude_id=company.id):
                raise CompanyInnTaken()
            _apply_registry(company, await _registry_record(sources, inn))
    if "legal_form" in changes and company.inn and changes["legal_form"] != company.legal_form:
        raise CompanyLegalFormLocked()
    if "name" in changes and await repository.name_taken(
        session, user_id, changes["name"], exclude_id=company.id
    ):
        raise CompanyNameTaken()
    for field, value in changes.items():
        setattr(company, field, value)
    # От профиля зависят подбор и решения банка — что поменяли и на что, видно в журнале
    await audit.record(session, _entry("company.update", company, user_id, actor_role, {"changes": changes}))
    await session.commit()
    await session.refresh(company)
    return company


async def delete_company(
    session: AsyncSession, company: Company, user_id: uuid.UUID | None = None, actor_role: str | None = None
) -> None:
    """Вместе с компанией база удаляет её показатели, участников и консультации (ON DELETE
    CASCADE). Компанию с заявками удалить нельзя: заявки — банковские записи (RESTRICT)."""
    entry = _entry("company.delete", company, user_id, actor_role, {"inn": company.inn, "name": company.name})
    await repository.delete(session, company)
    try:
        await audit.record(session, entry)  # запись журнала переживает компанию: внешних ключей у неё нет
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise CompanyHasApplications() from exc


async def get_finances(session: AsyncSession, company: Company) -> FinanceSummary:
    finances = await _finances(session, company.id, FINANCE_MONTHS)
    return FinanceSummary(
        company_id=company.id,
        months=finances,
        pmkm=finances[-1].pmkm if finances else None,
        recommended_strategy=recommend_strategy(finances),
    )


async def get_profile(session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID) -> CompanyProfile:
    """Профиль компании для других модулей. Пользователь не участник — CompanyNotFound."""
    return await build_profile(session, await get_company(session, company_id, user_id))


async def profile_for_processing(session: AsyncSession, company_id: uuid.UUID) -> CompanyProfile:
    """Профиль для конвейера банка (действует система, а не пользователь), поэтому без проверки
    участника. Вызывать только из обработки уже отправленной заявки, не из ручек клиента."""
    company = await repository.get(session, company_id)
    if company is None:
        raise CompanyNotFound()
    return await build_profile(session, company)


async def build_profile(session: AsyncSession, company: Company) -> CompanyProfile:
    year = await _finances(session, company.id, YEAR_MONTHS)
    recent = year[-FINANCE_MONTHS:]
    if year:
        annual_revenue, source = estimate_annual_revenue(year), "finances"
    elif company.declared_annual_revenue is not None:
        annual_revenue, source = company.declared_annual_revenue, "declared"
    else:
        annual_revenue, source = 0, "none"
    return CompanyProfile(
        id=company.id,
        name=company.name,
        legal_form=company.legal_form,
        activity=company.activity,
        annual_revenue=annual_revenue,
        revenue_source=source,
        business_size=business_size_by_revenue(annual_revenue),
        finances=recent,
        recommended_strategy=recommend_strategy(recent),
        inn=company.inn,
        ogrn=company.ogrn,
        registration_date=company.registration_date,
        business_age_months=business_age_months(company.registration_date, today()),
        okved=company.okved,
        employees_count=company.employees_count,
        existing_debt=company.existing_debt,
        monthly_debt_payment=company.monthly_debt_payment,
    )


async def _member_or_not_found(
    session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[Company, CompanyMember]:
    found = await repository.get_membership(session, company_id, user_id)
    if found is None:
        raise CompanyNotFound()
    return found


def _membership(member: CompanyMember) -> Membership:
    return Membership(
        company_id=member.company_id,
        user_id=member.user_id,
        role=member.role,
        can_submit=member.can_submit,
        permissions=member_permissions(member.role, member.can_submit),
    )


async def _finances(session: AsyncSession, company_id: uuid.UUID, months: int) -> list[FinanceMonth]:
    return [
        FinanceMonth.model_validate(row)
        for row in await repository.list_finances(session, company_id, months)
    ]


async def member_user_ids(session: AsyncSession, company_id: uuid.UUID) -> list[uuid.UUID]:
    """Все участники компании — кому сообщить о заявке. Права смотреть заявку есть у каждого."""
    return await repository.member_user_ids(session, company_id)
