"""Рабочее место банка: очередь ручной проверки, карточка заявки, «взять в работу», решение менеджера.

Решение менеджера проходит через ту же машину состояний и пишет такую же строку решения, как
автоматическое, — только с автором и обоснованием вместо версии политики. Двое менеджеров не решат
одну заявку дважды: взять можно только свободную, решать — только свою; версию заявки проверяют
If-Match и БД (оптимистическая блокировка). Аналитик видит всё, но не решает.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.money import annuity_payment
from app.core.rules import load_rules, rules_settings
from app.modules.applications.application import views
from app.modules.applications.application.decision_views import decision_fields, offer_view, risk_view
from app.modules.applications.application.services import check_version
from app.modules.applications.application.workflow import commit, transition
from app.modules.applications.domain import state_machine
from app.modules.applications.domain.bank_values import (
    BankApplicationView,
    BankEventView,
    DecisionRecord,
    InfoItem,
    ManualDecision,
    ManualOutcome,
    OfferTerms,
    QueueRow,
    RulesView,
    SourceView,
    StaffView,
)
from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus
from app.modules.applications.domain.errors import (
    AlreadyAssigned,
    ApplicationNotFound,
    InvalidDecision,
    InvalidTransition,
    NotAssignee,
)
from app.modules.applications.domain.values import Details
from app.modules.applications.infrastructure import repository
from app.modules.applications.infrastructure.models import Application
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.catalog.application import services as catalog
from app.modules.catalog.domain.constants import PURPOSE_TITLES
from app.modules.catalog.domain.errors import CreditProductNotFound
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.domain.values import CompanyProfile
from app.modules.decisions.application import services as decisions
from app.modules.decisions.domain.constants import OFFER_OUTCOMES, DecisionOrigin, DecisionOutcome
from app.modules.decisions.domain.policy import Offer
from app.modules.documents.application import services as documents
from app.modules.enrichment.application import services as enrichment
from app.modules.enrichment.domain.constants import SOURCE_TITLES
from app.modules.identity.application import services as identity
from app.modules.identity.domain.constants import UserRole
from app.modules.recommendations.application import services as recommendations
from app.modules.scoring.application import services as scoring

TAKE = "take"
MANUAL = {
    ManualOutcome.APPROVE: (Action.APPROVE, DecisionOutcome.APPROVED),
    ManualOutcome.APPROVE_WITH_CHANGES: (Action.APPROVE_WITH_CHANGES, DecisionOutcome.APPROVED_WITH_CHANGES),
    ManualOutcome.REJECT: (Action.REJECT, DecisionOutcome.REJECTED),
    ManualOutcome.REQUEST_INFO: (Action.REQUEST_INFO, DecisionOutcome.NEEDS_INFO),
}


@dataclass(frozen=True)
class Staff:
    """Кто сотрудник банка для сценария: id и роль (из CurrentUser модуля identity)."""

    id: uuid.UUID
    role: UserRole


async def _get(session: AsyncSession, application_id: uuid.UUID) -> Application:
    application = await repository.get(session, application_id)
    if application is None or application.status == ApplicationStatus.DRAFT:
        raise ApplicationNotFound()  # черновик — дело клиента, банк его не видит
    return application


def _staff(user_id: uuid.UUID | None, names: dict[uuid.UUID, str]) -> StaffView | None:
    return StaffView(id=user_id, full_name=names.get(user_id, "—")) if user_id else None


def _actions(application: Application, user: Staff) -> list[str]:
    if user.role != UserRole.MANAGER or application.status != ApplicationStatus.MANUAL_REVIEW:
        return []
    if application.assignee_id == user.id:
        return [outcome.value for outcome in ManualOutcome]
    return [TAKE] if application.assignee_id is None else []


async def _queue_fields(
    session: AsyncSession, application: Application, staff: dict[uuid.UUID, str], names: dict[str, str]
) -> dict:
    snapshot = application.company_snapshot or {}
    scored = await scoring.latest(session, application.id)
    card = scored[1] if scored else None
    submitted = await repository.last_event(session, application.id, Action.SUBMIT)
    escalation = None
    if application.status == ApplicationStatus.MANUAL_REVIEW:
        escalation = await repository.last_event(session, application.id, Action.ESCALATE)
    base = views.summary(application, names)
    return {
        "id": application.id,
        "number": application.number,
        "company_id": application.company_id,
        "company_name": snapshot.get("name", ""),
        "company_inn": snapshot.get("inn"),
        "status": base.status,
        "product": base.product,
        "amount": application.amount,
        "term_months": application.term_months,
        "submitted_at": submitted.created_at if submitted else None,
        "status_changed_at": application.status_changed_at,
        "assignee": _staff(application.assignee_id, staff),
        "score": card.score if card else None,
        "grade": card.grade if card else None,
        "review_reason": escalation.comment if escalation else None,
        "version": application.version,
    }


async def queue(
    session: AsyncSession,
    catalog_session: AsyncSession,
    statuses: set[ApplicationStatus],
    *,
    assignee: str,
    user: Staff,
    limit: int,
) -> list[QueueRow]:
    """Очередь: assignee = any — все, me — мои, none — никем не взятые."""
    applications = await repository.bank_queue(
        session,
        statuses,
        assignee_id=user.id if assignee == "me" else None,
        unassigned=assignee == "none",
        limit=limit,
    )
    staff = await identity.names(session, {a.assignee_id for a in applications if a.assignee_id})
    names = await views.product_names(catalog_session)
    return [QueueRow(**await _queue_fields(session, a, staff, names)) for a in applications]


async def detail(
    session: AsyncSession, catalog_session: AsyncSession, application_id: uuid.UUID, user: Staff
) -> BankApplicationView:
    """Всё, на чём основано решение: снимок профиля, ответы источников, оценка с факторами,
    решения (автоматические — с версией политики), документы и история с авторами."""
    application = await _get(session, application_id)
    history = await repository.events(session, application.id)
    rows = await decisions.list_for_application(session, application.id)
    staff = await identity.names(
        session,
        ({application.assignee_id} | {row.decided_by_id for row in rows} | {e.actor_user_id for e in history})
        - {None},
    )
    names = await views.product_names(catalog_session)
    scored = await scoring.latest(session, application.id)
    card = scored[1] if scored else None

    latest_sources = {
        result.source: result for result in await enrichment.list_for_application(session, application.id)
    }
    proposal = None
    if (
        application.status == ApplicationStatus.MANUAL_REVIEW
        and rows
        and rows[-1].origin == DecisionOrigin.AUTO
    ):
        proposal = offer_view(rows[-1], names)  # расчёт политики или встречное, которое клиент оспорил

    return BankApplicationView(
        **await _queue_fields(session, application, staff, names),
        purpose=application.purpose,
        purpose_title=PURPOSE_TITLES[application.purpose] if application.purpose else None,
        purpose_details=application.purpose_details,
        has_collateral=application.has_collateral,
        details=Details.model_validate(application.details or {}),
        company=application.company_snapshot,
        sources=[
            SourceView(**result.model_dump(exclude={"id"}), title=SOURCE_TITLES[result.source])
            for result in latest_sources.values()
        ],
        risk=risk_view(card),
        proposal=proposal,
        strategy_limits=(
            recommendations.strategy_limits(
                CompanyProfile.model_validate(application.company_snapshot), card.grade if card else None
            )
            if application.company_snapshot
            else None
        ),
        decisions=[
            DecisionRecord(
                **decision_fields(row, card, names),
                id=row.id,
                policy_version=row.policy_version,
                policy_hash=row.policy_hash,
                decided_by=_staff(row.decided_by_id, staff),
                requested_product_slug=row.requested_product_slug,
                requested_amount=row.requested_amount,
                requested_term_months=row.requested_term_months,
            )
            for row in reversed(rows)
        ],
        documents=[
            views.document_view(file) for file in await documents.list_documents(session, application.id)
        ],
        history=[
            BankEventView(
                **views.event_view(event).model_dump(),
                reason_code=event.reason_code,
                payload=event.payload,
                actor_name=staff.get(event.actor_user_id) if event.actor_user_id else None,
            )
            for event in history
        ],
        actions=_actions(application, user),
    )


async def take(
    session: AsyncSession, application_id: uuid.UUID, user: Staff, expected_version: int | None
) -> None:
    """Взять заявку в работу. Свою — повторно можно (ничего не меняется), чужую — 409."""
    application = await _get(session, application_id)
    check_version(application, expected_version)
    if application.status != ApplicationStatus.MANUAL_REVIEW:
        raise InvalidTransition("В работу берут заявки на ручной проверке")
    if application.assignee_id == user.id:
        return
    if application.assignee_id is not None:
        name = (await identity.names(session, {application.assignee_id})).get(application.assignee_id)
        raise AlreadyAssigned(f"Заявку уже ведёт {name}" if name else None)
    application.assignee_id = user.id
    audit.stage(
        session,
        AuditEntry(
            actor=AuditActor.BANK,
            action="application.assign",
            entity_type="application",
            entity_id=str(application.id),
            actor_user_id=user.id,
            actor_role=user.role,
            data={"number": application.number, "assignee_id": user.id},
        ),
    )
    await commit(session)  # параллельно взял другой — 409 application_changed


def _issue(code: str, field: str | None, message: str) -> dict:
    return {"code": code, "field": field, "message": message}


async def _offer(
    catalog_session: AsyncSession,
    application: Application,
    outcome: ManualOutcome,
    terms: OfferTerms | None,
    proposal_rate: float | None,
) -> tuple[CreditProductData, Offer]:
    """Условия менеджера — в границах продукта. «Одобрить» — как просили, «на других условиях» —
    что-то из продукта, суммы, срока должно отличаться."""
    terms = terms or OfferTerms()
    slug = terms.product_slug or application.product_slug
    amount = terms.amount or application.amount
    term = terms.term_months or application.term_months
    try:
        product = await catalog.get_product_by_slug(catalog_session, slug)
    except CreditProductNotFound as exc:
        raise InvalidDecision(
            issues=[_issue("unknown_product", "offer.product_slug", "Такого продукта нет")]
        ) from exc
    rate = terms.rate if terms.rate is not None else proposal_rate or product.rate_to
    issues = []
    if not product.min_amount <= amount <= product.max_amount:
        issues.append(_issue("amount_out_of_range", "offer.amount", "Сумма вне границ продукта"))
    if not product.min_term_months <= term <= product.max_term_months:
        issues.append(_issue("term_out_of_range", "offer.term_months", "Срок вне границ продукта"))
    if not product.rate_from <= rate <= product.rate_to:
        issues.append(
            _issue(
                "rate_out_of_range",
                "offer.rate",
                f"Ставка продукта — от {product.rate_from} до {product.rate_to} %",
            )
        )
    changed = (slug, amount, term) != (application.product_slug, application.amount, application.term_months)
    if outcome == ManualOutcome.APPROVE and changed:
        issues.append(
            _issue(
                "offer_changed", "offer", "Условия отличаются от заявки — это «одобрить на других условиях»"
            )
        )
    if outcome == ManualOutcome.APPROVE_WITH_CHANGES and not changed:
        issues.append(_issue("offer_unchanged", "offer", "Условия совпадают с заявкой — это «одобрить»"))
    if issues:
        raise InvalidDecision(issues=issues)
    return product, Offer(product.slug, amount, term, rate, annuity_payment(amount, rate, term))


def _info_items(data: ManualDecision) -> list[dict]:
    if not data.items:
        raise InvalidDecision(
            issues=[_issue("items_required", "items", "Перечислите, что дополнить клиенту")]
        )
    return [
        _issue(item.document.value, f"documents.{item.document.value}", item.message)
        if item.document
        else _issue(f"manager_question_{number}", None, item.message)
        for number, item in enumerate(data.items, start=1)
    ]


async def decide(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application_id: uuid.UUID,
    user: Staff,
    data: ManualDecision,
    expected_version: int | None,
) -> None:
    """Решение менеджера по заявке на ручной проверке — с обоснованием, которое увидит клиент."""
    application = await _get(session, application_id)
    check_version(application, expected_version)
    action, outcome = MANUAL[data.outcome]
    state_machine.resolve(application.status, action, Actor.BANK)  # не на ручной проверке — 409
    if application.assignee_id != user.id:
        raise NotAssignee()

    rows = await decisions.list_for_application(session, application.id)
    auto = next((row for row in reversed(rows) if row.origin == DecisionOrigin.AUTO), None)
    product = offer = None
    if outcome in OFFER_OUTCOMES:
        terms = data.offer
        with_changes = data.outcome == ManualOutcome.APPROVE_WITH_CHANGES
        if terms is None and with_changes and auto and auto.offer_amount:
            # Условия не переданы — берём расчёт кредитной политики (его менеджер видит в proposal)
            terms = OfferTerms(
                product_slug=auto.offer_product_slug,
                amount=auto.offer_amount,
                term_months=auto.offer_term_months,
                rate=auto.offer_rate,
            )
        product, offer = await _offer(
            catalog_session, application, data.outcome, terms, auto.offer_rate if auto else None
        )
    if data.outcome == ManualOutcome.REQUEST_INFO and not data.items:
        data = data.model_copy(update={"items": [InfoItem(message=data.comment)]})  # вопрос — в обосновании
    items = _info_items(data) if data.outcome == ManualOutcome.REQUEST_INFO else None
    hints = data.hints or (list(auto.hints or []) if auto and outcome != DecisionOutcome.NEEDS_INFO else [])

    row = decisions.record_manual(
        session,
        application.id,
        outcome=outcome,
        requested=(application.product_slug, application.amount, application.term_months),
        offer=offer,
        offer_product_id=product.id if product else None,
        decided_by_id=user.id,
        comment=data.comment,
        hints=hints,
    )
    transition(
        session,
        application,
        action,
        Actor.BANK,
        user_id=user.id,
        actor_role=user.role,
        reason_code="manager_decision",
        comment=data.comment,
        payload={"items": items} if items else {"decision_id": str(row.id)},
    )
    if row.offer_valid_until:
        application.expires_at = row.offer_valid_until  # предложение действует столько, сколько решение
    await commit(session)  # параллельно решил другой — 409 application_changed


def rules() -> list[RulesView]:
    """Действующие правила: ровно те файлы, версии и хеши которых пишутся в оценки и решения."""
    files = {"scoring": rules_settings.SCORING_RULESET, "credit_policy": rules_settings.CREDIT_POLICY}
    return [
        RulesView(kind=kind, version=f.version, title=f.data["title"], sha256=f.sha256, content=f.text)
        for kind, f in ((kind, load_rules(name)) for kind, name in files.items())
    ]
