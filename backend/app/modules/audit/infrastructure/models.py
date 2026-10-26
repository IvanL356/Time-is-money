import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, JsonType, SerialId, check_in, str_enum, utcnow
from app.modules.audit.domain.constants import AuditActor


class AuditRecord(CoreBase):
    """Неизменяемый журнал аудита: кто, когда, что и почему. Только INSERT — UPDATE, DELETE
    и TRUNCATE отклоняет триггер в БД; целостность подтверждает цепочка хешей (domain/chain.py).

    Внешних ключей нет намеренно: запись должна пережить удаление пользователя или заявки."""

    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(check_in("actor", AuditActor), name="actor_valid"),
        Index("audit_log_entity_type_entity_id_id_idx", "entity_type", "entity_id", "id"),
        Index("audit_log_occurred_at_brin_idx", "occurred_at", postgresql_using="brin"),
    )

    id: Mapped[int] = mapped_column(SerialId, primary_key=True, autoincrement=True)  # порядок цепочки
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    actor: Mapped[AuditActor] = mapped_column(str_enum(AuditActor))
    actor_user_id: Mapped[uuid.UUID | None]
    actor_role: Mapped[str | None] = mapped_column(String(32))  # owner, accountant, manager, analyst…
    action: Mapped[str] = mapped_column(String(64))  # application.submit, decision.made…
    entity_type: Mapped[str] = mapped_column(String(32))  # application, company…
    entity_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)  # почему: комментарий, код причины
    # Подробности: из какого статуса в какой, версии правил скоринга и кредитной политики…
    data: Mapped[dict | None] = mapped_column(JsonType)
    request_id: Mapped[str | None] = mapped_column(String(64))  # связь с логами запроса
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)
