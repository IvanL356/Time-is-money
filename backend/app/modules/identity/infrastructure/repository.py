import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain.constants import UserRole
from app.modules.identity.infrastructure.models import User


async def get_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email.lower()))


async def get_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def list_by_ids(session: AsyncSession, user_ids: set[uuid.UUID]) -> list[User]:
    if not user_ids:
        return []
    return list(await session.scalars(select(User).where(User.id.in_(user_ids))))


def add(session: AsyncSession, user: User) -> None:
    session.add(user)


async def ids_with_role(session: AsyncSession, role: UserRole) -> list[uuid.UUID]:
    query = select(User.id).where(User.role == role, User.is_active)
    return list(await session.scalars(query.order_by(User.id)))
