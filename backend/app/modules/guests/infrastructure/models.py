import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, utcnow


class GuestSession(CoreBase):
    """Гостевая сессия браузера: регистрации нет, консультации принадлежат сессии.

    Сам токен в базе не хранится — только его SHA-256: утечка таблицы не даёт войти в чужие чаты.
    """

    __tablename__ = "guest_sessions"
    __table_args__ = (Index("guest_sessions_expires_at_idx", "expires_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
