import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import Field

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.audit.domain.constants import AuditActor


@dataclass(frozen=True)
class AuditEntry:
    """Что записать в журнал: кто, что сделал, с чем и почему. Время, номер запроса и хеши
    добавляет сервис аудита при записи."""

    actor: AuditActor
    action: str  # application.submit, decision.auto, company.update…
    entity_type: str  # application, company
    entity_id: str
    actor_user_id: uuid.UUID | None = None
    actor_role: str | None = None
    reason: str | None = None
    data: dict[str, Any] | None = field(default=None)


class AuditRecordView(CustomModel):
    id: int
    occurred_at: UtcDatetime
    actor: AuditActor
    actor_user_id: uuid.UUID | None
    actor_role: str | None
    action: str
    entity_type: str
    entity_id: str
    reason: str | None
    data: dict | None
    request_id: str | None = Field(description="Номер запроса — по нему находятся строки логов")
    prev_hash: str
    hash: str


class ChainCheck(CustomModel):
    intact: bool = Field(description="Цепочка хешей сходится: записи не меняли и не удаляли")
    checked: int = Field(description="Сколько записей проверено")
    broken_at: int | None = Field(description="id первой записи, где цепочка не сходится")
    last_hash: str | None
    checked_at: datetime
