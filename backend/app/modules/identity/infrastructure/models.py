import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, TimestampMixin, check_in, str_enum
from app.modules.identity.domain.constants import UserRole


class User(TimestampMixin, CoreBase):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint(check_in("role", UserRole), name="role_valid"),
        Index("users_created_at_idx", "created_at"),  # регистрации по периодам
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))
    # Клиент или сотрудник банка. Регистрация через API создаёт только клиентов;
    # сотрудников банка заводят тестовые данные (в банке — его система учёта персонала)
    role: Mapped[UserRole] = mapped_column(
        str_enum(UserRole), default=UserRole.CLIENT, server_default=UserRole.CLIENT.value
    )
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
