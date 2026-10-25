from pydantic import Field

from app.core.schemas import CustomModel, UtcDatetime


class GuestSessionCreated(CustomModel):
    access_token: str = Field(description="Передавать в заголовке Authorization: Bearer <token>")
    token_type: str = "bearer"
    expires_at: UtcDatetime
