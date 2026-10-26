import uuid

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.enrichment.domain.constants import ExternalSource, SourceStatus


class SourceResult(CustomModel):
    """Ответ источника по заявке — так его видят другие модули (конвейер, кабинет менеджера)."""

    id: uuid.UUID
    source: ExternalSource
    status: SourceStatus
    attempts: int
    latency_ms: int | None
    data: dict | None
    error: str | None
    fetched_at: UtcDatetime
