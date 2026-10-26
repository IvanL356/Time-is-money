"""Уведомления в кабинете — фасад модуля. Только внутри продукта: без email, SMS и мессенджеров.

Что и о чём сообщать, решает модуль, где произошло событие (тексты о заявке — в applications);
здесь — кому доставить и как показать ленту. Уведомления сохраняются вместе с событием: откатилось
событие — нет и уведомления.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.modules.companies.application import services as companies
from app.modules.identity.application import services as identity
from app.modules.identity.domain.constants import UserRole
from app.modules.notifications.domain.errors import NotificationNotFound
from app.modules.notifications.domain.values import Audience, Notice, NotificationFeed, NotificationView
from app.modules.notifications.infrastructure import repository
from app.modules.notifications.infrastructure.models import Notification
from app.modules.notifications.infrastructure.pending import pending, take_pending


def stage(session: AsyncSession, notice: Notice) -> None:
    """Уведомление сохранится вместе с изменением (write_pending перед commit) или пропадёт при откате."""
    pending(session).append(notice)


async def _recipients(session: AsyncSession, audience: Audience) -> list[uuid.UUID]:
    users = list(audience.user_ids)
    if audience.company_id:
        users += await companies.member_user_ids(session, audience.company_id)
    if audience.bank_role:
        users += await identity.user_ids_with_role(session, UserRole(audience.bank_role))
    return list(dict.fromkeys(user for user in users if user and user != audience.exclude_user_id))


async def write_pending(session: AsyncSession) -> None:
    for notice in take_pending(session):
        for user_id in await _recipients(session, notice.audience):
            repository.add(
                session,
                Notification(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    application_id=notice.application_id,
                    kind=notice.kind,
                    title=notice.title,
                    body=notice.body,
                ),
            )


async def feed(
    session: AsyncSession, user_id: uuid.UUID, *, unread_only: bool, limit: int
) -> NotificationFeed:
    rows = await repository.feed(session, user_id, unread_only=unread_only, limit=limit)
    return NotificationFeed(
        unread_count=await repository.unread_count(session, user_id),
        items=[NotificationView.model_validate(row) for row in rows],
    )


async def mark_read(
    session: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID
) -> NotificationView:
    """Чужое уведомление — как несуществующее (404)."""
    row = await repository.get_own(session, user_id, notification_id)
    if row is None:
        raise NotificationNotFound()
    if row.read_at is None:
        row.read_at = utcnow()
        await session.commit()
    return NotificationView.model_validate(row)


async def mark_all_read(session: AsyncSession, user_id: uuid.UUID) -> int:
    count = await repository.mark_all_read(session, user_id, utcnow())
    await session.commit()
    return count
