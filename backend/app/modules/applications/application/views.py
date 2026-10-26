"""Сборка ответа «заявка глазами клиента» — всё, что нужно экрану, без знания правил банка."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.money import annuity_payment
from app.modules.applications.application.decision_views import decision_view
from app.modules.applications.application.services import checklist
from app.modules.applications.domain import state_machine
from app.modules.applications.domain.constants import (
    ACTION_TITLES,
    FINAL_STATUSES,
    STAGE_TITLES,
    Action,
    Actor,
    ApplicationStatus,
    Stage,
)
from app.modules.applications.domain.permissions import (
    CLIENT_ACTION_PERMISSIONS,
    EDIT,
    EDITABLE_STATUSES,
    UPLOAD_DOCUMENT,
)
from app.modules.applications.domain.state_machine import TransitionContext
from app.modules.applications.domain.statuses import STATUS_INFO
from app.modules.applications.domain.timeline import MILESTONES, remaining
from app.modules.applications.domain.values import (
    ApplicationSummary,
    ApplicationView,
    ChecklistView,
    DecisionView,
    Details,
    DocumentView,
    EstimateView,
    EventView,
    InfoRequestView,
    IssueView,
    NextStepView,
    ProductView,
    StageView,
    StatusView,
)
from app.modules.applications.infrastructure import repository
from app.modules.applications.infrastructure.models import Application, ApplicationEvent
from app.modules.catalog.application import services as catalog
from app.modules.catalog.domain.constants import PURPOSE_TITLES
from app.modules.companies.application import services as companies
from app.modules.companies.domain.constants import MEMBER_ROLE_TITLES, CompanyPermission
from app.modules.companies.domain.values import Membership
from app.modules.decisions.application import services as decisions
from app.modules.decisions.domain.constants import DecisionOutcome
from app.modules.documents.application import services as documents
from app.modules.documents.domain.constants import KIND_TITLES
from app.modules.documents.domain.values import DocumentInfo
from app.modules.scoring.application import services as scoring

ACTOR_ROLE_TITLES = {
    **{role.value: title for role, title in MEMBER_ROLE_TITLES.items()},
    "manager": "Менеджер банка",
    "analyst": "Кредитный аналитик",
}
STAGES = list(Stage)

S = ApplicationStatus
# Где клиент видит решение банка: предложение, отказ и всё, что после предложения
DECISION_STATUSES = frozenset(
    {S.PRE_APPROVED, S.PRE_APPROVED_WITH_CHANGES, S.REJECTED, S.OFFER_ACCEPTED, S.DOCUMENTS_READY, S.SIGNED}
    | {S.DISBURSED}
)
# Решения для клиента; «ручная проверка» и «нужны уточнения» видны через статус заявки
CLIENT_OUTCOMES = frozenset(
    {DecisionOutcome.APPROVED, DecisionOutcome.APPROVED_WITH_CHANGES, DecisionOutcome.REJECTED}
)


def status_view(status: ApplicationStatus) -> StatusView:
    info = STATUS_INFO[status]
    return StatusView(
        code=status,
        title=info.title,
        description=info.description,
        next_step=info.next_step,
        stage=info.stage,
        stage_title=STAGE_TITLES[info.stage],
        waiting_for=info.waiting_for,
        is_final=status in FINAL_STATUSES,
    )


def summary(application: Application, product_names: dict[str, str]) -> ApplicationSummary:
    return ApplicationSummary(
        id=application.id,
        number=application.number,
        company_id=application.company_id,
        status=status_view(application.status),
        product=_product(application, product_names),
        amount=application.amount,
        term_months=application.term_months,
        purpose=application.purpose,
        created_at=application.created_at,
        updated_at=application.updated_at,
    )


def _product(application: Application, product_names: dict[str, str]) -> ProductView | None:
    if not application.product_slug:
        return None
    return ProductView(slug=application.product_slug, name=product_names.get(application.product_slug))


async def product_names(catalog_session: AsyncSession) -> dict[str, str]:
    return {product.slug: product.name for product in await catalog.list_products(catalog_session)}


def _actor_title(event: ApplicationEvent) -> str:
    if event.actor == Actor.SYSTEM:
        return "Банк (автоматически)"
    return ACTOR_ROLE_TITLES.get(event.actor_role or "", "Банк" if event.actor == Actor.BANK else "Клиент")


def document_view(info: DocumentInfo) -> DocumentView:
    fields = info.model_dump(include=set(DocumentView.model_fields) - {"kind_title"})
    return DocumentView(**fields, kind_title=KIND_TITLES[info.kind])


def event_view(event: ApplicationEvent) -> EventView:
    return EventView(
        id=event.id,
        at=event.created_at,
        action=event.action,
        action_title=ACTION_TITLES[event.action],
        from_status=event.from_status,
        to_status=event.to_status,
        to_title=STATUS_INFO[event.to_status].title,
        actor=event.actor,
        actor_title=_actor_title(event),
        comment=event.comment,
    )


def _progress(status: ApplicationStatus, history: list[ApplicationEvent]) -> list[StageView]:
    current = STATUS_INFO[status].stage
    reached = {STATUS_INFO[event.to_status].stage for event in history}
    finished = status in FINAL_STATUSES
    states = []
    for stage in STAGES:
        if stage == current:
            state = "current"
        elif stage in reached or (STAGES.index(stage) < STAGES.index(current) and not finished):
            state = "done"
        else:
            state = "skipped" if finished else "todo"
        states.append(StageView(stage=stage, title=STAGE_TITLES[stage], state=state))
    return states


def _next_steps(application: Application, decision_days: int | None) -> list[NextStepView]:
    values = {"decision_days": decision_days or 2, "offer_days": decisions.active_policy().offer_valid_days}
    steps = []
    for index, milestone in enumerate(remaining(application.status)):
        info = MILESTONES[milestone]
        steps.append(
            NextStepView(
                code=milestone,
                title=info.title,
                description=info.description,
                waiting_for=info.waiting_for,
                expected=info.expected.format(**values) if info.expected else None,
                deadline=application.expires_at if index == 0 else None,
                current=index == 0,
            )
        )
    return steps


def _actions(application: Application, membership: Membership, context: TransitionContext) -> list[str]:
    actions = [
        action.value
        for action in state_machine.available_actions(application.status, Actor.CLIENT, context)
        if membership.can(CLIENT_ACTION_PERMISSIONS.get(action, CompanyPermission.SUBMIT_APPLICATION))
    ]
    if application.status in EDITABLE_STATUSES and membership.can(CompanyPermission.PREPARE_APPLICATION):
        actions += [EDIT, UPLOAD_DOCUMENT]
    return actions


async def client_decision(
    session: AsyncSession, application: Application, history: list[ApplicationEvent], names: dict[str, str]
) -> DecisionView | None:
    """Решение банка — когда оно есть и относится к текущему статусу. После отмены или истечения
    срока предложения клиент по-прежнему видит, что ему предлагали."""
    after_decision = bool(history) and history[-1].from_status in DECISION_STATUSES
    if application.status not in DECISION_STATUSES and not (
        application.status in (S.CANCELLED, S.EXPIRED) and after_decision
    ):
        return None
    decision = await decisions.latest(session, application.id)
    if decision is None or decision.outcome not in CLIENT_OUTCOMES:
        return None
    scored = await scoring.latest(session, application.id)
    return decision_view(decision, scored[1] if scored else None, names)


async def view(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application: Application,
    membership: Membership,
    user_id: uuid.UUID,
) -> ApplicationView:
    history = await repository.events(session, application.id)
    company = await companies.get_company(session, application.company_id, user_id)
    names = await product_names(catalog_session)
    context = TransitionContext(
        client_escalations=await repository.client_escalations(session, application.id)
    )

    check = None
    if application.status in EDITABLE_STATUSES:
        profile = await companies.build_profile(session, company)
        issues = await checklist(session, catalog_session, application, profile)
        check = ChecklistView(ready=not issues, issues=[IssueView(**vars(issue)) for issue in issues])

    info_request = None
    if application.status == ApplicationStatus.NEEDS_INFO:
        request = await repository.last_event(session, application.id, Action.REQUEST_INFO)
        if request:
            info_request = InfoRequestView(
                requested_at=request.created_at,
                deadline=application.expires_at,
                comment=request.comment,
                items=[IssueView(**item) for item in (request.payload or {}).get("items", [])],
            )

    estimate = None
    product = next(
        (p for p in await catalog.list_products(catalog_session) if p.slug == application.product_slug),
        None,
    )
    if product and application.amount and application.term_months:
        estimate = EstimateView(
            rate_from=product.rate_from,
            rate_to=product.rate_to,
            monthly_payment_from=annuity_payment(
                application.amount, product.rate_from, application.term_months
            ),
            monthly_payment_to=annuity_payment(application.amount, product.rate_to, application.term_months),
        )

    submitted = next((event.created_at for event in history if event.action == Action.SUBMIT), None)
    files = await documents.list_documents(session, application.id)
    base = summary(application, names)
    return ApplicationView(
        **base.model_dump(),
        company_name=company.name,
        purpose_title=PURPOSE_TITLES[application.purpose] if application.purpose else None,
        purpose_details=application.purpose_details,
        has_collateral=application.has_collateral,
        details=Details.model_validate(application.details or {}),
        version=application.version,
        expires_at=application.expires_at,
        submitted_at=submitted,
        progress=_progress(application.status, history),
        next_steps=_next_steps(application, product.decision_days if product else None),
        actions=_actions(application, membership, context),
        checklist=check,
        info_request=info_request,
        estimate=estimate,
        decision=await client_decision(session, application, history, names),
        documents=[document_view(file) for file in files],
        history=[event_view(event) for event in history],
    )
