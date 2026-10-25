import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.consultations.infrastructure.models import Consultation, ConsultationMessage


async def list_by_guest(session: AsyncSession, guest_session_id: uuid.UUID) -> list[Consultation]:
    query = (
        select(Consultation)
        .where(Consultation.guest_session_id == guest_session_id)
        .order_by(Consultation.created_at.desc())
    )
    return list(await session.scalars(query))


async def get_owned(
    session: AsyncSession, consultation_id: uuid.UUID, guest_session_id: uuid.UUID
) -> Consultation | None:
    query = select(Consultation).where(
        Consultation.id == consultation_id, Consultation.guest_session_id == guest_session_id
    )
    return await session.scalar(query)


async def list_messages(
    session: AsyncSession, consultation_id: uuid.UUID, limit: int | None = None
) -> list[ConsultationMessage]:
    """Сообщения по времени; с limit — последние limit штук."""
    query = select(ConsultationMessage).where(ConsultationMessage.consultation_id == consultation_id)
    query = query.order_by(ConsultationMessage.created_at.desc())
    if limit:
        query = query.limit(limit)
    return list(reversed(list(await session.scalars(query))))
