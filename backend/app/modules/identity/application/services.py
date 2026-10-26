"""Сценарии модуля identity. Другим модулям достаточно CurrentUser из api и имён пользователей
для экранов (names) — пароли и токены наружу не выходят."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain.constants import UserRole
from app.modules.identity.domain.errors import EmailTaken, InvalidCredentials, InvalidToken
from app.modules.identity.infrastructure import repository, security
from app.modules.identity.infrastructure.config import auth_settings
from app.modules.identity.infrastructure.models import User


async def register(
    session: AsyncSession, *, email: str, password: str, full_name: str, phone: str | None
) -> User:
    if await repository.get_by_email(session, email):
        raise EmailTaken()
    user = User(
        id=uuid.uuid4(),
        email=email.lower(),
        password_hash=await security.hash_password(password),
        full_name=full_name,
        phone=phone,
    )
    repository.add(session, user)
    await session.commit()
    await session.refresh(user)
    return user


async def login(session: AsyncSession, email: str, password: str) -> str:
    """Проверяет пароль, запоминает время входа и выдаёт JWT. Токен нигде не хранится."""
    user = await repository.get_by_email(session, email)
    if not user or not user.is_active:
        raise InvalidCredentials()
    if not await security.verify_password(password, user.password_hash):
        raise InvalidCredentials()
    user.last_login_at = datetime.now(UTC)
    await session.commit()
    return security.create_access_token(user.id)


async def user_from_token(session: AsyncSession, token: str) -> User:
    user = await repository.get_by_id(session, security.decode_access_token(token))
    if not user or not user.is_active:
        raise InvalidToken()
    return user


def demo_email(path: str) -> str:
    """Чья тестовая учётка отвечает на запрос без токена (DEMO_OPEN_ACCESS): правила и журнал —
    аналитик, остальной раздел банка — менеджер, всё прочее — кабинет собственника сценариев."""
    if "/bank/audit" in path or "/bank/rules" in path:
        return auth_settings.DEMO_ANALYST_EMAIL
    if "/bank/" in path or path.endswith("/bank"):
        return auth_settings.DEMO_MANAGER_EMAIL
    return auth_settings.DEMO_CLIENT_EMAIL


async def demo_user(session: AsyncSession, path: str) -> User | None:
    """Тестовая учётка для запроса без токена; нет её в базе (данные не залиты) — None."""
    user = await repository.get_by_email(session, demo_email(path))
    return user if user and user.is_active else None


def demo_access_enabled() -> bool:
    return auth_settings.DEMO_OPEN_ACCESS


async def demo_session(session: AsyncSession) -> str:
    """Токен собственника сценариев — «гостевая сессия» ассистента на демо-стенде."""
    user = await repository.get_by_email(session, auth_settings.DEMO_CLIENT_EMAIL)
    if not user or not user.is_active:
        raise InvalidCredentials()
    return security.create_access_token(user.id)


async def names(session: AsyncSession, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Имена пользователей для экранов: кто взял заявку, кто принял решение."""
    return {user.id: user.full_name for user in await repository.list_by_ids(session, user_ids)}


def user_id_from_authorization(header: str | None) -> uuid.UUID | None:
    """Кто делает запрос — по заголовку Authorization, без обращения к БД: для лимитов частоты
    и Idempotency-Key. Есть ли такой пользователь и активен ли он, проверяет сама ручка."""
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    try:
        return security.decode_access_token(token.strip())
    except InvalidToken:
        return None


async def user_ids_with_role(session: AsyncSession, role: UserRole) -> list[uuid.UUID]:
    """Активные сотрудники банка с этой ролью — например, все менеджеры для уведомления об очереди."""
    return await repository.ids_with_role(session, role)
