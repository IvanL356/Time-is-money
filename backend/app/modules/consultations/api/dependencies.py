import uuid
from typing import Annotated

from fastapi import Depends

from app.core.database import CoreDb
from app.modules.consultations.application import services
from app.modules.consultations.infrastructure.models import Consultation
from app.modules.identity.api.dependencies import CurrentUser


async def owned_consultation(consultation_id: uuid.UUID, user: CurrentUser, session: CoreDb) -> Consultation:
    """Консультацию видит и продолжает только её автор; чужая — 404 consultation_not_found."""
    return await services.get_consultation(session, consultation_id, user.id)


OwnedConsultation = Annotated[Consultation, Depends(owned_consultation)]
