"""Аутентификация запроса. CurrentUser — публичный контракт identity: его подключают роутеры
всех модулей (единственное разрешённое обращение к api другого модуля, см. docs/STRUCTURE.md).
При распиле на сервисы его заменит проверка JWT в каждом сервисе или в шлюзе."""

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer

from app.core.config import settings
from app.core.database import CoreDb
from app.core.errors import NotAuthenticated
from app.modules.identity.application import services
from app.modules.identity.domain.constants import BANK_ROLES, UserRole
from app.modules.identity.domain.errors import AnalystOnly, BankStaffOnly, ClientOnly, ManagerOnly
from app.modules.identity.infrastructure.config import auth_settings
from app.modules.identity.infrastructure.models import User

# auto_error=False: без токена отвечаем своей ошибкой в общем формате {code, detail}
oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_PREFIX}/auth/login", auto_error=False)


async def get_current_user(
    request: Request, session: CoreDb, token: Annotated[str | None, Depends(oauth2_scheme)]
) -> User:
    if token:
        return await services.user_from_token(session, token)
    # Локальный стенд: фронтенд без входа — запрос от имени тестовой учётки (см. AuthConfig)
    if auth_settings.DEMO_OPEN_ACCESS and (user := await services.demo_user(session, request.url.path)):
        return user
    raise NotAuthenticated()


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_client(user: CurrentUser) -> User:
    """Представитель бизнеса. Сотрудник банка не заводит компании и консультации от имени клиента:
    кто принимает решения по заявкам, тот не подаёт их."""
    if user.role != UserRole.CLIENT:
        raise ClientOnly()
    return user


ClientUser = Annotated[User, Depends(get_client)]


async def get_bank_user(user: CurrentUser) -> User:
    """Сотрудник банка: менеджер или аналитик. Клиенту раздел банка не виден — 403."""
    if user.role not in BANK_ROLES:
        raise BankStaffOnly()
    return user


BankUser = Annotated[User, Depends(get_bank_user)]


async def get_manager(user: BankUser) -> User:
    """Менеджер — принимает решения. Аналитик смотрит, но не решает."""
    if user.role != UserRole.MANAGER:
        raise ManagerOnly()
    return user


Manager = Annotated[User, Depends(get_manager)]


async def get_analyst(user: BankUser) -> User:
    """Кредитный аналитик — журнал аудита: контроль отдельно от тех, кто принимает решения."""
    if user.role != UserRole.ANALYST:
        raise AnalystOnly()
    return user


Analyst = Annotated[User, Depends(get_analyst)]
