import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, SmallInteger, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, JsonType, check_in, str_enum, utcnow
from app.modules.enrichment.domain.constants import ExternalSource, SourceStatus


class EnrichmentResult(CoreBase):
    """Ответ внешнего источника по заявке. Повторный запрос (после уточнений или ретрая) —
    новая строка: видно, что и когда банк знал о клиенте при каждом решении."""

    __tablename__ = "enrichment_results"
    __table_args__ = (
        CheckConstraint(check_in("source", ExternalSource), name="source_valid"),
        CheckConstraint(check_in("status", SourceStatus), name="status_valid"),
        CheckConstraint("attempts >= 1 AND latency_ms >= 0", name="counters_valid"),
        Index(
            "enrichment_results_application_id_source_fetched_at_idx",
            "application_id",
            "source",
            "fetched_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    source: Mapped[ExternalSource] = mapped_column(str_enum(ExternalSource))
    status: Mapped[SourceStatus] = mapped_column(str_enum(SourceStatus))
    attempts: Mapped[int] = mapped_column(SmallInteger)  # сколько раз спрашивали, включая повторы
    latency_ms: Mapped[int | None]  # время последней попытки
    data: Mapped[dict | None] = mapped_column(JsonType)  # нормализованный ответ источника
    error: Mapped[str | None] = mapped_column(String(255))  # кратко, без персональных данных
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
