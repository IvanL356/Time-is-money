"""Конвейер обработки заявки: шаги, которые банк выполняет сам, без людей.

Действие клиента (отправка, ответ на уточнения) кладёт задачу в очередь processing_jobs в той
же транзакции, что и смену статуса, — задача не потеряется, даже если процесс упадёт сразу
после ответа клиенту. Затем шаги выполняются по текущему статусу заявки, пока для статуса есть
обработчик:

    Отправлена → Проверка данных → Сбор сведений → Оценка риска → Принятие решения → исход
                       ↘ Нужны уточнения      ↘ Ждём ответа источников (пауза, повтор) → менеджер

Шаг может попросить паузу (источник не ответил): задача остаётся в очереди с временем следующей
попытки, её подберёт воркер. Задачи раздаются через SELECT … FOR UPDATE SKIP LOCKED — несколько
воркеров не возьмут одну задачу.
"""

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import new_request_id, reset_request_id, set_request_id
from app.core.database import CatalogSessionFactory, CoreSessionFactory, utcnow
from app.core.money import format_rub
from app.integrations.external.client import get_external_sources
from app.modules.applications.application import assessment
from app.modules.applications.application.workflow import commit, draft_of, transition
from app.modules.applications.domain.checks import bank_issues
from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus, JobStatus
from app.modules.applications.domain.errors import ApplicationChanged
from app.modules.applications.domain.paperwork import (
    AgreementTerms,
    ScheduleLine,
    agreement_text,
    schedule_csv,
)
from app.modules.applications.infrastructure import repository
from app.modules.applications.infrastructure.config import applications_settings
from app.modules.applications.infrastructure.models import Application, ApplicationEvent, ProcessingJob
from app.modules.catalog.application import services as catalog
from app.modules.companies.application import services as companies
from app.modules.decisions.application import services as decisions
from app.modules.decisions.domain.constants import DecisionOutcome
from app.modules.documents.application import services as documents
from app.modules.documents.domain.constants import KIND_TITLES, DocumentKind, DocumentOrigin
from app.modules.documents.domain.values import NewDocument
from app.modules.enrichment.application import services as enrichment
from app.modules.enrichment.domain.constants import (
    REQUIRED_SOURCES,
    SOURCE_TITLES,
    ExternalSource,
    SourceStatus,
)
from app.modules.recommendations.domain.calculator import schedule
from app.modules.scoring.application import services as scoring
from app.modules.scoring.domain.facts import factor_values

logger = logging.getLogger(__name__)

MAX_STEPS = 12  # защита от зацикливания: шагов в одном прогоне не больше
RETRY_DELAY = timedelta(seconds=30)  # упавший шаг повторим не раньше
LEASE = timedelta(minutes=5)  # сколько задача считается занятой; дольше — воркер упал, задачу берёт другой


@dataclass(frozen=True)
class Pause:
    """Шаг просит подождать: задача вернётся в очередь и выполнится не раньше чем через seconds."""

    seconds: float


Step = Callable[[AsyncSession, AsyncSession, Application], Awaitable[Pause | None]]


RESTART_ACTIONS = (Action.SUBMIT, Action.RESUBMIT)


async def _round(session: AsyncSession, application: Application) -> list[ApplicationEvent]:
    """События текущего круга рассмотрения — с последней отправки или повторной отправки:
    сведения источников и попытки до неё не в счёт."""
    events = await repository.events(session, application.id)
    starts = [index for index, event in enumerate(events) if event.action in RESTART_ACTIONS]
    return events[starts[-1] :] if starts else events


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite отдаёт время без пояса


async def _since(session: AsyncSession, application: Application) -> datetime:
    return _utc((await _round(session, application))[0].created_at)


def _items(*issues: tuple[str, str | None, str]) -> dict:
    return {"items": [{"code": code, "field": field, "message": message} for code, field, message in issues]}


# --- Шаги ------------------------------------------------------------------------------------


async def _start_validation(
    session: AsyncSession, catalog_session: AsyncSession, application: Application
) -> None:
    transition(session, application, Action.START_VALIDATION, Actor.SYSTEM)


async def _validate(session: AsyncSession, catalog_session: AsyncSession, application: Application) -> None:
    """Проверка полноты банком: всего хватает — дальше сбор сведений; нет — уточнения со списком."""
    product = await catalog.get_product_by_slug(catalog_session, application.product_slug)
    profile = await companies.profile_for_processing(session, application.company_id)
    kinds = {document.kind for document in await documents.list_documents(session, application.id)}
    issues = bank_issues(draft_of(application), product, profile, kinds)
    if not issues:
        transition(session, application, Action.PASS_VALIDATION, Actor.SYSTEM)
        return
    transition(
        session,
        application,
        Action.REQUEST_INFO,
        Actor.SYSTEM,
        reason_code="missing_information",
        comment="Чтобы рассмотреть заявку, банку нужны дополнительные сведения",
        payload=_items(*((i.code, i.field, i.message) for i in issues)),
    )


async def _enrich(
    session: AsyncSession, catalog_session: AsyncSession, application: Application
) -> Pause | None:
    """Сведения из ЕГРЮЛ/ЕГРИП, «Прозрачного бизнеса» и БКИ. Запрашиваются только источники,
    которые ещё не ответили с момента отправки; обязательный не ответил — пауза и повтор,
    после последней попытки — менеджер. Без «Прозрачного бизнеса» оценка идёт дальше."""
    events = await _round(session, application)
    since = _utc(events[0].created_at)
    results = await enrichment.latest_since(session, application.id, since)
    missing = {s for s in ExternalSource if s not in results or results[s].status not in enrichment.USABLE}
    if missing:
        inn = (application.company_snapshot or {}).get("inn")
        results |= await enrichment.fetch(
            session, get_external_sources(), application.id, inn, since, missing
        )

    if results[ExternalSource.REGISTRY].status == SourceStatus.NOT_FOUND:
        transition(
            session,
            application,
            Action.REQUEST_INFO,
            Actor.SYSTEM,
            reason_code="registry_not_found",
            comment="ЕГРЮЛ/ЕГРИП не нашёл компанию по ИНН из профиля",
            payload=_items(
                ("company_inn", "company.inn", "Проверьте ИНН компании в профиле: реестр её не нашёл")
            ),
        )
        return None

    failed = sorted(s for s in REQUIRED_SOURCES if results[s].status not in enrichment.USABLE)
    if not failed:
        transition(session, application, Action.COMPLETE_ENRICHMENT, Actor.SYSTEM)
        return None

    names = ", ".join(f"«{SOURCE_TITLES[source]}»" for source in failed)
    delays = applications_settings.ENRICHMENT_RETRY_DELAYS_SECONDS
    waits = sum(1 for event in events if event.action == Action.WAIT_FOR_SOURCES)
    sources = [source.value for source in failed]
    if waits < len(delays):
        transition(
            session,
            application,
            Action.WAIT_FOR_SOURCES,
            Actor.SYSTEM,
            reason_code="sources_unavailable",
            comment=f"Источник {names} временно не отвечает — повторим запрос через {delays[waits]} с",
            payload={"sources": sources, "retry_in_seconds": delays[waits]},
        )
        return Pause(delays[waits])
    # Повторы исчерпаны: заявка не зависает, а уходит менеджеру (из ожидания источников).
    # Менеджеру — предварительная оценка по тем сведениям, что есть, с пометкой «неполные данные»
    facts = assessment.scoring_facts(application.company_snapshot or {}, results)
    scoring.score_application(session, application.id, facts, is_partial=True)
    transition(
        session,
        application,
        Action.WAIT_FOR_SOURCES,
        Actor.SYSTEM,
        reason_code="sources_unavailable",
        comment=f"Источник {names} не ответил после {waits + 1} попыток",
        payload={"sources": sources},
    )
    transition(
        session,
        application,
        Action.ESCALATE,
        Actor.SYSTEM,
        reason_code="sources_unavailable",
        comment=f"Источник {names} не ответил — заявку рассмотрит менеджер",
        payload={"sources": sources},
    )
    return None


async def _retry_enrichment(
    session: AsyncSession, catalog_session: AsyncSession, application: Application
) -> None:
    transition(session, application, Action.RETRY_ENRICHMENT, Actor.SYSTEM)


async def _results(session: AsyncSession, application: Application) -> assessment.Results:
    return await enrichment.latest_since(session, application.id, await _since(session, application))


async def _score(session: AsyncSession, catalog_session: AsyncSession, application: Application) -> None:
    """Оценка риска по снимку профиля и сведениям источников — с вкладом каждого фактора."""
    results = await _results(session, application)
    facts = assessment.scoring_facts(application.company_snapshot or {}, results)
    _row, card = scoring.score_application(
        session, application.id, facts, is_partial=assessment.is_partial(results)
    )
    transition(
        session,
        application,
        Action.COMPLETE_SCORING,
        Actor.SYSTEM,
        comment=f"Оценка риска: {card.score} баллов, класс {card.grade}",
        payload={"score": card.score, "grade": card.grade, "ruleset": card.ruleset_version},
    )


DECISION_ACTIONS = {
    DecisionOutcome.APPROVED: Action.APPROVE,
    DecisionOutcome.APPROVED_WITH_CHANGES: Action.APPROVE_WITH_CHANGES,
    DecisionOutcome.REJECTED: Action.REJECT,
    DecisionOutcome.MANUAL_REVIEW: Action.ESCALATE,
    DecisionOutcome.NEEDS_INFO: Action.REQUEST_INFO,
}


async def _decide(session: AsyncSession, catalog_session: AsyncSession, application: Application) -> None:
    """Кредитная логика: исход, условия, причины и подсказки — по политике из конфигурации."""
    scoring_id, card = await scoring.latest(session, application.id)
    results = await _results(session, application)
    facts = assessment.scoring_facts(application.company_snapshot or {}, results)
    kinds = {document.kind for document in await documents.list_documents(session, application.id)}
    decision_facts = assessment.decision_facts(
        facts,
        results,
        discrepancy_pct=factor_values(facts)["debt_discrepancy"],
        has_statements=DocumentKind.FINANCIAL_STATEMENT in kinds,
    )
    product = await catalog.get_product_by_slug(catalog_session, application.product_slug)
    row, decision = decisions.decide_automatically(
        session,
        application.id,
        product,
        application.amount,
        application.term_months,
        card,
        decision_facts,
        scoring_id,
    )
    transition(
        session,
        application,
        DECISION_ACTIONS[decision.outcome],
        Actor.SYSTEM,
        reason_code=decision.reasons[0].code if decision.reasons else None,
        comment="; ".join(reason.text for reason in decision.reasons),
        payload={"items": list(decision.info_items)} if decision.info_items else {"decision_id": str(row.id)},
    )
    if row.offer_valid_until and decision.outcome in (
        DecisionOutcome.APPROVED,
        DecisionOutcome.APPROVED_WITH_CHANGES,
    ):
        application.expires_at = row.offer_valid_until  # предложение действует столько, сколько решение


async def _prepare_documents(
    session: AsyncSession, catalog_session: AsyncSession, application: Application
) -> None:
    """Договор и график платежей по принятому предложению — документы банка в заявке."""
    offer = await decisions.latest_offer(session, application.id)
    product = await catalog.get_product_by_slug(catalog_session, offer.offer_product_slug)
    lines = [
        ScheduleLine(**row.model_dump())
        for row in schedule(offer.offer_amount, offer.offer_rate, offer.offer_term_months)
    ]
    snapshot = application.company_snapshot or {}
    terms = AgreementTerms(
        number=application.number,
        issued_on=utcnow().date(),
        borrower=snapshot.get("name", ""),
        inn=snapshot.get("inn"),
        ogrn=snapshot.get("ogrn"),
        product=product.name,
        amount=offer.offer_amount,
        term_months=offer.offer_term_months,
        rate=offer.offer_rate,
        monthly_payment=offer.offer_monthly_payment,
        total_payment=sum(line.payment for line in lines),
        decision_id=str(offer.id),
        policy_version=offer.policy_version,
    )
    created = []
    for kind, file_name, content_type, text in (
        (
            DocumentKind.LOAN_AGREEMENT,
            f"Договор {application.number}.txt",
            "text/plain",
            agreement_text(terms),
        ),
        (DocumentKind.PAYMENT_SCHEDULE, f"График {application.number}.csv", "text/csv", schedule_csv(lines)),
    ):
        row = documents.add_document(
            session,
            application.id,
            NewDocument(
                kind=kind,
                origin=DocumentOrigin.BANK,
                title=KIND_TITLES[kind],
                file_name=file_name,
                content_type=content_type,
                content=text.encode("utf-8"),
            ),
        )
        created.append({"id": str(row.id), "kind": kind, "sha256": row.sha256})
    transition(
        session,
        application,
        Action.PREPARE_DOCUMENTS,
        Actor.SYSTEM,
        comment="Сформированы кредитный договор и график платежей",
        payload={"decision_id": str(offer.id), "documents": created},
    )


async def _disburse(session: AsyncSession, catalog_session: AsyncSession, application: Application) -> None:
    """Выдача кредита (имитация): в продакшене здесь — платёжное поручение в АБС банка."""
    offer = await decisions.latest_offer(session, application.id)
    transfer_id = uuid.uuid4()
    transition(
        session,
        application,
        Action.DISBURSE,
        Actor.SYSTEM,
        comment=f"{format_rub(offer.offer_amount)} перечислены на счёт компании (выдача смоделирована)",
        payload={"amount": offer.offer_amount, "transfer_id": str(transfer_id), "simulated": True},
    )


STEPS: dict[ApplicationStatus, Step] = {
    ApplicationStatus.SUBMITTED: _start_validation,
    ApplicationStatus.VALIDATION: _validate,
    ApplicationStatus.ENRICHMENT: _enrich,
    ApplicationStatus.WAITING_EXTERNAL: _retry_enrichment,
    ApplicationStatus.SCORING: _score,
    ApplicationStatus.DECISION: _decide,
    ApplicationStatus.OFFER_ACCEPTED: _prepare_documents,
    ApplicationStatus.SIGNED: _disburse,
}


# --- Истечение сроков ----------------------------------------------------------------------

EXPIRY_REASONS = {
    ApplicationStatus.DRAFT: "Черновик долго не меняли — заявка закрыта",
    ApplicationStatus.NEEDS_INFO: "Банк не получил ответ на уточнения в срок",
    ApplicationStatus.PRE_APPROVED: "Предложение банка не принято в срок",
    ApplicationStatus.PRE_APPROVED_WITH_CHANGES: "Предложение банка не принято в срок",
    ApplicationStatus.DOCUMENTS_READY: "Документы не подписаны в срок",
}


async def expire_due(now: datetime | None = None, limit: int = 100) -> int:
    """Закрыть заявки, у которых прошёл срок действия клиента. Каждая — своей транзакцией с
    проверкой версии: успел клиент действовать в последний момент — его действие важнее."""
    now = now or utcnow()
    async with CoreSessionFactory() as session:
        due = await repository.expired_ids(session, set(EXPIRY_REASONS), now, limit)
    closed = 0
    for application_id in due:
        async with CoreSessionFactory() as session:
            application = await repository.get(session, application_id)
            expires_at = application.expires_at if application else None
            if application is None or application.status not in EXPIRY_REASONS or expires_at is None:
                continue
            if _utc(expires_at) > now:
                continue
            transition(
                session,
                application,
                Action.EXPIRE,
                Actor.SYSTEM,
                reason_code="deadline_passed",
                comment=EXPIRY_REASONS[application.status],
            )
            try:
                await commit(session)
            except ApplicationChanged:
                continue
            closed += 1
    return closed


# --- Очередь ---------------------------------------------------------------------------------


async def enqueue(session: AsyncSession, application_id: uuid.UUID) -> None:
    """Задача «выполнить шаги» — в той же транзакции, что и действие клиента. Одна активная
    задача на заявку (частичный уникальный индекс): повтор действия не задвоит обработку."""
    if await repository.active_job(session, application_id) is None:
        session.add(ProcessingJob(application_id=application_id))


async def process(
    session: AsyncSession, catalog_session: AsyncSession, application_id: uuid.UUID
) -> Pause | None:
    """Выполнить шаги по текущему статусу, пока для статуса есть обработчик или шаг не попросил паузу."""
    for _ in range(MAX_STEPS):
        application = await repository.get(session, application_id)
        step = STEPS.get(application.status) if application else None
        if step is None:
            return None
        pause = await step(session, catalog_session, application)
        await commit(session)
        if pause:
            return pause
    return None


def _due(now: datetime):
    return or_(
        and_(ProcessingJob.status == JobStatus.PENDING, ProcessingJob.run_after <= now),
        and_(ProcessingJob.status == JobStatus.RUNNING, ProcessingJob.locked_until < now),  # воркер упал
    )


async def claim(application_id: uuid.UUID | None = None, now: datetime | None = None) -> uuid.UUID | None:
    """Взять задачу, срок которой подошёл (своей заявки — для выполнения сразу после действия
    клиента; любую — для воркера). Возвращает id заявки или None."""
    now = now or utcnow()
    async with CoreSessionFactory() as session:
        query = select(ProcessingJob).where(_due(now)).order_by(ProcessingJob.run_after).limit(1)
        if application_id is not None:
            query = query.where(ProcessingJob.application_id == application_id)
        job = await session.scalar(query.with_for_update(skip_locked=True))
        if job is None:
            return None
        job.status, job.attempts, job.locked_until = JobStatus.RUNNING, job.attempts + 1, now + LEASE
        claimed = job.application_id
        await session.commit()
        return claimed


async def execute(application_id: uuid.UUID) -> None:
    """Выполнить шаги взятой задачи. Сбой шага не теряет заявку: задача остаётся в очереди
    с ошибкой и временем следующей попытки; после JOB_MAX_ATTEMPTS — failed."""
    async with CoreSessionFactory() as session, CatalogSessionFactory() as catalog_session:
        try:
            pause = await process(session, catalog_session, application_id)
        except Exception as exc:
            await session.rollback()
            logger.exception(
                "Заявка %s: шаг конвейера не выполнен, задача останется в очереди", application_id
            )
            job = await repository.active_job(session, application_id)
            exhausted = job.attempts >= applications_settings.JOB_MAX_ATTEMPTS
            job.status = JobStatus.FAILED if exhausted else JobStatus.PENDING
            job.last_error, job.run_after = repr(exc)[:500], utcnow() + RETRY_DELAY
        else:
            job = await repository.active_job(session, application_id)
            if pause:
                job.status, job.run_after = JobStatus.PENDING, utcnow() + timedelta(seconds=pause.seconds)
            else:
                job.status = JobStatus.DONE
        job.locked_until = None
        await session.commit()


async def run_due(
    limit: int = 20, now: datetime | None = None, should_stop: Callable[[], bool] = lambda: False
) -> int:
    """Один проход воркера: выполнить до limit задач, срок которых подошёл. Возвращает сколько.
    should_stop — пора останавливаться: начатая задача доделывается, новая не берётся."""
    done = 0
    while done < limit and not should_stop() and (application_id := await claim(now=now)) is not None:
        # Свой номер у каждой задачи воркера: по нему связаны её логи, запросы к источникам и аудит
        token = set_request_id(f"job-{new_request_id()[:16]}")
        try:
            await execute(application_id)
        finally:
            reset_request_id(token)
        done += 1
    return done


async def kick(application_id: uuid.UUID) -> None:
    """Сразу выполнить шаги после действия клиента — если так настроено (PIPELINE_INLINE)."""
    if applications_settings.PIPELINE_INLINE and await claim(application_id) is not None:
        await execute(application_id)
