import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus, JobStatus
from app.modules.applications.infrastructure.models import Application, ApplicationEvent, ProcessingJob


async def get(session: AsyncSession, application_id: uuid.UUID) -> Application | None:
    """Свежая строка из БД, даже если в сессии уже есть старая копия: конвейер и клиент
    меняют заявку в разных сессиях."""
    return await session.get(Application, application_id, populate_existing=True)


async def list_for_company(session: AsyncSession, company_id: uuid.UUID) -> list[Application]:
    query = (
        select(Application)
        .where(Application.company_id == company_id)
        .order_by(Application.created_at.desc())
    )
    return list(await session.scalars(query))


async def number_taken(session: AsyncSession, number: str) -> bool:
    return await session.scalar(select(Application.id).where(Application.number == number)) is not None


async def events(session: AsyncSession, application_id: uuid.UUID) -> list[ApplicationEvent]:
    query = select(ApplicationEvent).where(ApplicationEvent.application_id == application_id)
    return list(await session.scalars(query.order_by(ApplicationEvent.id)))


async def last_event(
    session: AsyncSession, application_id: uuid.UUID, action: Action
) -> ApplicationEvent | None:
    query = (
        select(ApplicationEvent)
        .where(ApplicationEvent.application_id == application_id, ApplicationEvent.action == action)
        .order_by(ApplicationEvent.id.desc())
        .limit(1)
    )
    return await session.scalar(query)


async def client_escalations(session: AsyncSession, application_id: uuid.UUID) -> int:
    query = select(func.count()).where(
        ApplicationEvent.application_id == application_id,
        ApplicationEvent.action == Action.ESCALATE,
        ApplicationEvent.actor == Actor.CLIENT,
    )
    return await session.scalar(query) or 0


async def active_job(session: AsyncSession, application_id: uuid.UUID) -> ProcessingJob | None:
    query = select(ProcessingJob).where(
        ProcessingJob.application_id == application_id,
        ProcessingJob.status.in_([JobStatus.PENDING, JobStatus.RUNNING]),
    )
    return await session.scalar(query)


async def bank_queue(
    session: AsyncSession,
    statuses: set[ApplicationStatus],
    *,
    assignee_id: uuid.UUID | None = None,
    unassigned: bool = False,
    limit: int = 50,
) -> list[Application]:
    """Заявки для банка: черновиков банк не видит; дольше всех ждущие — первыми."""
    query = select(Application).where(
        Application.status.in_(statuses), Application.status != ApplicationStatus.DRAFT
    )
    if assignee_id is not None:
        query = query.where(Application.assignee_id == assignee_id)
    if unassigned:
        query = query.where(Application.assignee_id.is_(None))
    return list(await session.scalars(query.order_by(Application.status_changed_at).limit(limit)))


async def expired_ids(
    session: AsyncSession, statuses: set[ApplicationStatus], now: datetime, limit: int
) -> list[uuid.UUID]:
    """Заявки, у которых прошёл срок действия клиента (expires_at), — для закрытия воркером."""
    query = (
        select(Application.id)
        .where(Application.status.in_(statuses), Application.expires_at <= now)
        .order_by(Application.expires_at)
        .limit(limit)
    )
    return list(await session.scalars(query))
