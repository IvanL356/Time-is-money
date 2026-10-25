from fastapi import APIRouter, status

from app.core.database import CoreDb
from app.modules.guests.api.schemas import GuestSessionCreated
from app.modules.guests.application import services

router = APIRouter(tags=["Гостевая сессия"])


@router.post("/guest-session", response_model=GuestSessionCreated, status_code=status.HTTP_201_CREATED)
async def create_guest_session(session: CoreDb):
    """Гостевая сессия без регистрации. Тело запроса не нужно. Токен открывает доступ к своим
    консультациям `/assistant/chats`; истёк — 401, фронт заводит новую сессию сам."""
    guest, token = await services.create_session(session)
    return GuestSessionCreated(access_token=token, expires_at=guest.expires_at)
