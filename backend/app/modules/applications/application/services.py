"""Сценарии заявки — публичный фасад модуля applications.

Каждое изменение статуса проходит через transition(): машина состояний решает, возможен ли
переход, здесь же пишется строка истории. Права клиента — по роли в компании
(domain/permissions.py). Двое не перезапишут друг друга: If-Match с версией заявки и
оптимистическая блокировка в БД.
"""

import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.modules.applications.application import pipeline
from app.modules.applications.application.workflow import commit, deadline, draft_of, transition
from app.modules.applications.domain import state_machine
from app.modules.applications.domain.checks import Issue, bank_issues, form_issues
from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus
from app.modules.applications.domain.errors import (
    ApplicationIncomplete,
    ApplicationNotEditable,
    ApplicationNotFound,
    ApplicationPermissionDenied,
    InfoStillMissing,
    OfferExpired,
    SignatureExpired,
    UnknownProduct,
    VersionMismatch,
)
from app.modules.applications.domain.permissions import CLIENT_ACTION_PERMISSIONS, EDITABLE_STATUSES
from app.modules.applications.domain.state_machine import TransitionContext
from app.modules.applications.infrastructure import repository
from app.modules.applications.infrastructure.models import Application, ApplicationEvent
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.catalog.application import services as catalog
from app.modules.catalog.domain.errors import CreditProductNotFound
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.application import services as companies
from app.modules.companies.domain.constants import CompanyPermission
from app.modules.companies.domain.errors import CompanyNotFound
from app.modules.companies.domain.values import CompanyProfile, Membership
from app.modules.decisions.application import services as decisions
from app.modules.documents.application import services as documents
from app.modules.documents.domain.constants import CLIENT_KINDS, DocumentOrigin
from app.modules.documents.domain.values import DocumentInfo, NewDocument
from app.modules.recommendations.application import services as recommendations
from app.modules.recommendations.domain.strategy_limits import StrategyLimits
from app.modules.scoring.application import services as scoring

DRAFT_FIELDS = ("amount", "term_months", "purpose", "purpose_details", "has_collateral")
REQUESTABLE_DOCUMENTS = frozenset(kind.value for kind in CLIENT_KINDS)  # пункт запроса = вид документа


# --- Доступ, версия, переход ---------------------------------------------------------------


async def access(
    session: AsyncSession, application_id: uuid.UUID, user_id: uuid.UUID, permission: CompanyPermission
) -> tuple[Application, Membership]:
    """Заявка и права пользователя в её компании. Чужая заявка — как несуществующая (404)."""
    application = await repository.get(session, application_id)
    if application is None:
        raise ApplicationNotFound()
    try:
        membership = await companies.get_membership(session, application.company_id, user_id)
    except CompanyNotFound as exc:
        raise ApplicationNotFound() from exc
    if not membership.can(permission):
        raise ApplicationPermissionDenied(_permission_hint(permission))
    return application, membership


def _permission_hint(permission: CompanyPermission) -> str:
    return {
        CompanyPermission.SUBMIT_APPLICATION: "Отправить или отозвать заявку может собственник или сотрудник "
        "с полномочием на подачу",
        CompanyPermission.ACCEPT_OFFER: "Принять условия банка может только собственник или руководитель",
        CompanyPermission.SIGN_DOCUMENTS: "Подписать документы может только собственник или руководитель",
    }.get(permission, ApplicationPermissionDenied.detail)


def check_version(application: Application, expected: int | None) -> None:
    if expected is not None and expected != application.version:
        raise VersionMismatch()


# --- Черновик ------------------------------------------------------------------------------


async def _product(catalog_session: AsyncSession, slug: str) -> CreditProductData:
    try:
        return await catalog.get_product_by_slug(catalog_session, slug)
    except CreditProductNotFound as exc:
        raise UnknownProduct() from exc


async def _number(session: AsyncSession) -> str:
    """Номер для людей: К-20261020-7F3A. Совпадение — пробуем другой."""
    while True:
        number = f"К-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(2).upper()}"
        if not await repository.number_taken(session, number):
            return number


async def create_draft(
    session: AsyncSession,
    catalog_session: AsyncSession,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    prefill: dict,
) -> Application:
    """Черновик заявки — сразу с тем, что клиент выбрал в подборе или калькуляторе. Данные
    компании в форму не вводятся: они берутся из профиля."""
    membership = (
        await companies.get_access(session, company_id, user_id, CompanyPermission.PREPARE_APPLICATION)
    ).membership
    application = Application(
        id=uuid.uuid4(),
        number=await _number(session),
        company_id=company_id,
        created_by_id=user_id,
        status=ApplicationStatus.DRAFT,
        expires_at=deadline(ApplicationStatus.DRAFT),
        details={},
    )
    await _apply_changes(catalog_session, application, prefill)
    session.add(application)
    session.add(
        ApplicationEvent(
            application_id=application.id,
            action=Action.CREATE,
            to_status=ApplicationStatus.DRAFT,
            actor=Actor.CLIENT,
            actor_user_id=user_id,
            actor_role=membership.role,
        )
    )
    audit.stage(
        session,
        AuditEntry(
            actor=AuditActor.CLIENT,
            action="application.create",
            entity_type="application",
            entity_id=str(application.id),
            actor_user_id=user_id,
            actor_role=membership.role,
            data={
                "number": application.number,
                "company_id": company_id,
                "product_slug": application.product_slug,
            },
        ),
    )
    await commit(session)
    return await repository.get(session, application.id)


async def _apply_changes(catalog_session: AsyncSession, application: Application, changes: dict) -> None:
    if "product_slug" in changes:
        if slug := changes["product_slug"]:
            product = await _product(catalog_session, slug)
            application.product_id, application.product_slug = product.id, product.slug
        else:
            application.product_id = application.product_slug = None
    for field in DRAFT_FIELDS:
        if field in changes:
            value = changes[field]
            setattr(application, field, bool(value) if field == "has_collateral" else value)
    if (details := changes.get("details")) is not None:
        # Части формы обновляются по отдельности: прислали только залог — контакты остаются
        merged = {**(application.details or {}), **details}
        application.details = {key: value for key, value in merged.items() if value is not None}


async def update_draft(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    changes: dict,
    expected_version: int | None,
) -> Application:
    application, _membership = await access(
        session, application_id, user_id, CompanyPermission.PREPARE_APPLICATION
    )
    if application.status not in EDITABLE_STATUSES:
        raise ApplicationNotEditable()
    check_version(application, expected_version)
    await _apply_changes(catalog_session, application, changes)
    if application.status == ApplicationStatus.DRAFT:
        application.expires_at = deadline(ApplicationStatus.DRAFT)  # черновик живёт с последней правки
    await commit(session)
    return await repository.get(session, application.id)


# --- Проверки ------------------------------------------------------------------------------


async def checklist(
    session: AsyncSession, catalog_session: AsyncSession, application: Application, profile: CompanyProfile
) -> list[Issue]:
    """Что мешает отправить заявку сейчас: ошибки формы, а в «Нужны уточнения» — ещё и то,
    что банк просил, но клиент пока не добавил."""
    product = await _product(catalog_session, application.product_slug) if application.product_slug else None
    issues = form_issues(draft_of(application), product, profile)
    if application.status == ApplicationStatus.NEEDS_INFO and product:
        issues += await open_requests(session, application, product, profile)
    return issues


async def open_requests(
    session: AsyncSession, application: Application, product: CreditProductData, profile: CompanyProfile
) -> list[Issue]:
    """Пункты последнего запроса банка, которые ещё не выполнены."""
    request = await repository.last_event(session, application.id, Action.REQUEST_INFO)
    items = (request.payload or {}).get("items", []) if request else []
    requested = {item["code"] for item in items}
    kinds = {document.kind for document in await documents.list_documents(session, application.id)}
    issues = [
        issue
        for issue in bank_issues(draft_of(application), product, profile, kinds)
        if issue.code in requested
    ]
    # Документ, который банк попросил отдельно (кредитная логика или менеджер), — пока не загружен
    known = {issue.code for issue in issues}
    issues += [
        Issue(item["code"], item.get("field"), item["message"])
        for item in items
        if item["code"] in REQUESTABLE_DOCUMENTS and item["code"] not in kinds and item["code"] not in known
    ]
    return issues


def _issues(issues: list[Issue]) -> list[dict]:
    return [{"code": issue.code, "field": issue.field, "message": issue.message} for issue in issues]


# --- Действия клиента ----------------------------------------------------------------------


async def _client_action(
    session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    action: Action,
    expected_version: int | None,
) -> tuple[Application, Membership]:
    application, membership = await access(
        session, application_id, user_id, CLIENT_ACTION_PERMISSIONS[action]
    )
    check_version(application, expected_version)
    context = TransitionContext(
        client_escalations=await repository.client_escalations(session, application.id)
    )
    state_machine.resolve(application.status, action, Actor.CLIENT, context)  # недопустимо — 409 до проверок
    return application, membership


async def submit(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    expected_version: int | None,
) -> Application:
    """Отправить черновик в банк. Ошибки формы — 422 со списком; дальше заявку проверяет конвейер."""
    application, membership = await _client_action(
        session, application_id, user_id, Action.SUBMIT, expected_version
    )
    profile = await companies.build_profile(
        session, await companies.get_company(session, application.company_id, user_id)
    )
    if issues := await checklist(session, catalog_session, application, profile):
        raise ApplicationIncomplete(issues=_issues(issues))
    application.company_snapshot = profile.model_dump(mode="json")
    application.submitted_by_id = user_id
    transition(session, application, Action.SUBMIT, Actor.CLIENT, user_id=user_id, actor_role=membership.role)
    await pipeline.enqueue(session, application.id)
    await commit(session)
    await pipeline.kick(application.id)
    return await repository.get(session, application.id)


async def resubmit(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    expected_version: int | None,
) -> Application:
    """Вернуть дополненную заявку на проверку. Если банк просил то, что ещё не добавлено, —
    422 со списком: заявка не уйдёт по кругу впустую."""
    application, membership = await _client_action(
        session, application_id, user_id, Action.RESUBMIT, expected_version
    )
    profile = await companies.build_profile(
        session, await companies.get_company(session, application.company_id, user_id)
    )
    if issues := await checklist(session, catalog_session, application, profile):
        raise InfoStillMissing(issues=_issues(issues))
    application.company_snapshot = profile.model_dump(mode="json")  # профиль могли дополнить
    transition(
        session, application, Action.RESUBMIT, Actor.CLIENT, user_id=user_id, actor_role=membership.role
    )
    await pipeline.enqueue(session, application.id)
    await commit(session)
    await pipeline.kick(application.id)
    return await repository.get(session, application.id)


async def cancel(
    session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    expected_version: int | None,
    reason: str | None,
) -> Application:
    application, membership = await _client_action(
        session, application_id, user_id, Action.CANCEL, expected_version
    )
    transition(
        session,
        application,
        Action.CANCEL,
        Actor.CLIENT,
        user_id=user_id,
        actor_role=membership.role,
        comment=reason,
    )
    await commit(session)
    return await repository.get(session, application.id)


async def escalate(
    session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    expected_version: int | None,
    comment: str | None,
) -> Application:
    """Не устроило встречное предложение — попросить менеджера пересмотреть. Один раз на заявку."""
    application, membership = await _client_action(
        session, application_id, user_id, Action.ESCALATE, expected_version
    )
    transition(
        session,
        application,
        Action.ESCALATE,
        Actor.CLIENT,
        user_id=user_id,
        actor_role=membership.role,
        reason_code="client_request",
        comment=comment or "Клиент просит менеджера пересмотреть предложение",
        context=TransitionContext(
            client_escalations=await repository.client_escalations(session, application.id)
        ),
    )
    application.assignee_id = None  # пересмотр — в общую очередь, возьмёт свободный менеджер
    await commit(session)
    return await repository.get(session, application.id)


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite отдаёт время без пояса


def _check_deadline(application: Application, error: type[Exception]) -> None:
    """Срок действия клиента прошёл, а воркер ещё не закрыл заявку, — действие уже недоступно."""
    if application.expires_at is not None and _utc(application.expires_at) <= utcnow():
        raise error()


async def accept_offer(
    session: AsyncSession, application_id: uuid.UUID, user_id: uuid.UUID, expected_version: int | None
) -> Application:
    """Принять условия банка — собственник или руководитель. Дальше банк сам сформирует договор
    и график платежей."""
    application, membership = await _client_action(
        session, application_id, user_id, Action.ACCEPT_OFFER, expected_version
    )
    _check_deadline(application, OfferExpired)
    offer = await decisions.latest_offer(session, application.id)
    transition(
        session,
        application,
        Action.ACCEPT_OFFER,
        Actor.CLIENT,
        user_id=user_id,
        actor_role=membership.role,
        payload={
            "decision_id": str(offer.id),
            "amount": offer.offer_amount,
            "term_months": offer.offer_term_months,
            "rate": offer.offer_rate,
        },
    )
    await pipeline.enqueue(session, application.id)
    await commit(session)
    await pipeline.kick(application.id)
    return await repository.get(session, application.id)


async def sign(
    session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    expected_version: int | None,
    document_hashes: set[str] | None,
) -> Application:
    """Подписать договор и график (имитация). Передаются хеши документов, которые клиент открыл:
    подписывается ровно то, что он видел; None — текущие версии. Дальше банк сам выдаёт кредит."""
    application, membership = await _client_action(
        session, application_id, user_id, Action.SIGN, expected_version
    )
    _check_deadline(application, SignatureExpired)
    signed = await documents.sign_bank_documents(session, application.id, user_id, document_hashes, utcnow())
    transition(
        session,
        application,
        Action.SIGN,
        Actor.CLIENT,
        user_id=user_id,
        actor_role=membership.role,
        comment="Документы подписаны в кабинете (подписание смоделировано)",
        payload={
            "method": "simulated",
            "documents": [{"id": str(doc.id), "kind": doc.kind, "sha256": doc.sha256} for doc in signed],
        },
    )
    await pipeline.enqueue(session, application.id)
    await commit(session)
    await pipeline.kick(application.id)
    return await repository.get(session, application.id)


# --- Документы -----------------------------------------------------------------------------


async def upload_document(
    session: AsyncSession, application_id: uuid.UUID, user_id: uuid.UUID, document: NewDocument
) -> DocumentInfo:
    application, membership = await access(
        session, application_id, user_id, CompanyPermission.PREPARE_APPLICATION
    )
    if application.status not in EDITABLE_STATUSES:
        raise ApplicationNotEditable("Документы добавляются в черновик или по запросу банка")
    row = documents.add_document(
        session,
        application.id,
        document.model_copy(update={"origin": DocumentOrigin.CLIENT, "uploaded_by_id": user_id}),
    )
    application.updated_at = utcnow()  # новая версия заявки: её полнота изменилась
    audit.stage(
        session,
        AuditEntry(
            actor=AuditActor.CLIENT,
            action="document.upload",
            entity_type="application",
            entity_id=str(application.id),
            actor_user_id=user_id,
            actor_role=membership.role,
            data={
                "document_id": row.id,
                "kind": row.kind,
                "size_bytes": row.size_bytes,
                "sha256": row.sha256,
            },
        ),
    )
    await commit(session)
    return DocumentInfo.model_validate(row)


async def delete_document(
    session: AsyncSession, application_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    """Удалить загруженный клиентом файл — пока заявку можно менять (черновик или уточнения)."""
    application, membership = await access(
        session, application_id, user_id, CompanyPermission.PREPARE_APPLICATION
    )
    if application.status not in EDITABLE_STATUSES:
        raise ApplicationNotEditable("Документы удаляются из черновика или при уточнениях")
    removed = await documents.delete_client_document(session, application.id, document_id)
    application.updated_at = utcnow()  # новая версия заявки: её полнота изменилась
    audit.stage(
        session,
        AuditEntry(
            actor=AuditActor.CLIENT,
            action="document.delete",
            entity_type="application",
            entity_id=str(application.id),
            actor_user_id=user_id,
            actor_role=membership.role,
            data={"document_id": removed.id, "kind": removed.kind, "sha256": removed.sha256},
        ),
    )
    await commit(session)


async def list_documents(
    session: AsyncSession, application_id: uuid.UUID, user_id: uuid.UUID
) -> list[DocumentInfo]:
    application, _membership = await access(session, application_id, user_id, CompanyPermission.VIEW)
    return await documents.list_documents(session, application.id)


async def get_document(
    session: AsyncSession, application_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[DocumentInfo, bytes]:
    application, _membership = await access(session, application_id, user_id, CompanyPermission.VIEW)
    return await documents.get_document(session, application.id, document_id)


async def list_for_company(session: AsyncSession, company_id: uuid.UUID) -> list[Application]:
    """Заявки компании. Право смотреть их проверяет вызывающий (участник компании)."""
    return await repository.list_for_company(session, company_id)


async def strategy_limits(session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID) -> StrategyLimits:
    """Лимиты по стратегиям для клиента. Класс риска — из оценки последней оценённой заявки
    компании (scoring_results); заявок ещё не было — предварительный по профилю. Чужая
    компания — CompanyNotFound."""
    profile = await companies.get_profile(session, company_id, user_id)
    grade = None
    for application in await repository.list_for_company(session, company_id):  # новые сверху
        if scored := await scoring.latest(session, application.id):
            grade = scored[1].grade
            break
    return recommendations.strategy_limits(profile, grade)
