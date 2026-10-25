"""Гостевая сессия запроса. CurrentGuest — публичный контракт guests: его подключают роутеры
модулей с личными данными гостя (единственное разрешённое обращение к api другого модуля,
см. docs/STRUCTURE.md). Регистрации и паролей нет — только случайный токен сессии."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.database import CoreDb
from app.modules.guests.application import services
from app.modules.guests.domain.errors import GuestSessionRequired
from app.modules.guests.infrastructure.models import GuestSession

# auto_error=False: без токена отвечаем своей ошибкой в общем формате {code, detail}
bearer_scheme = HTTPBearer(auto_error=False, description="Токен из POST /assistant/guest-session")


async def get_current_guest(
    session: CoreDb, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]
) -> GuestSession:
    if credentials is None or not credentials.credentials:
        raise GuestSessionRequired()
    return await services.guest_from_token(session, credentials.credentials)


CurrentGuest = Annotated[GuestSession, Depends(get_current_guest)]
