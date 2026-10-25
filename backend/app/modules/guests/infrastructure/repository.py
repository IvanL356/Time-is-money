from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.guests.infrastructure.models import GuestSession


async def get_active(session: AsyncSession, token_hash: str, now: datetime) -> GuestSession | None:
    query = select(GuestSession).where(GuestSession.token_hash == token_hash, GuestSession.expires_at > now)
    return await session.scalar(query)


def add(session: AsyncSession, guest: GuestSession) -> None:
    session.add(guest)
