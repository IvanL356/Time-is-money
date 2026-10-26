import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, check_in, str_enum, utcnow
from app.modules.notifications.domain.constants import NotificationKind


class Notification(CoreBase):
    """Уведомление одному пользователю в кабинете. Смена статуса заявки — по строке каждому
    участнику компании; прочитанное помечается read_at, а не удаляется."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(check_in("kind", NotificationKind), name="kind_valid"),
        Index("notifications_user_id_created_at_idx", "user_id", "created_at"),  # лента пользователя
        Index("notifications_user_id_read_at_idx", "user_id", "read_at"),  # счётчик непрочитанных
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    kind: Mapped[NotificationKind] = mapped_column(str_enum(NotificationKind))
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
