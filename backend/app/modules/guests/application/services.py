"""Сценарии модуля guests. Другие модули сюда не ходят: им достаточно CurrentGuest из api."""

import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.modules.guests.domain.errors import InvalidGuestSession
from app.modules.guests.infrastructure import repository, security
from app.modules.guests.infrastructure.config import guest_settings
from app.modules.guests.infrastructure.models import GuestSession


async def create_session(session: AsyncSession) -> tuple[GuestSession, str]:
    """Новая гостевая сессия. Токен возвращается один раз — в базе остаётся только его хеш."""
    token = security.new_token()
    guest = GuestSession(
        id=uuid.uuid4(),
        token_hash=security.token_hash(token),
        expires_at=utcnow() + timedelta(hours=guest_settings.GUEST_SESSION_TTL_HOURS),
    )
    repository.add(session, guest)
    await session.commit()
    return guest, token


async def guest_from_token(session: AsyncSession, token: str) -> GuestSession:
    guest = await repository.get_active(session, security.token_hash(token), utcnow())
    if guest is None:
        raise InvalidGuestSession()
    return guest
