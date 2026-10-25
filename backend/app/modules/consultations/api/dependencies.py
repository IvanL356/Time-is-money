import uuid
from typing import Annotated

from fastapi import Depends

from app.core.database import CoreDb
from app.modules.consultations.application import services
from app.modules.consultations.infrastructure.models import Consultation
from app.modules.guests.api.dependencies import CurrentGuest


async def owned_consultation(chat_id: uuid.UUID, guest: CurrentGuest, session: CoreDb) -> Consultation:
    """Чат видит и продолжает только гостевая сессия, которая его начала; чужой — 404 chat_not_found."""
    return await services.get_consultation(session, chat_id, guest.id)


OwnedConsultation = Annotated[Consultation, Depends(owned_consultation)]
