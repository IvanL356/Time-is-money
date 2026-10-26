"""История консультаций: диалоги, сообщения и подборы кредита в них (docs/DATABASE.md)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, JsonType, TimestampMixin, check_in, str_enum, utcnow
from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.companies.domain.constants import Strategy
from app.modules.consultations.domain.constants import MessageRole


class Consultation(TimestampMixin, CoreBase):
    __tablename__ = "consultations"
    __table_args__ = (
        # Изоляция на уровне БД: консультация — только о компании, где пользователь участник
        ForeignKeyConstraint(
            ["company_id", "user_id"],
            ["company_members.company_id", "company_members.user_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("strategy", Strategy), name="strategy_valid"),
        Index("consultations_user_id_created_at_idx", "user_id", "created_at"),
        Index("consultations_company_id_idx", "company_id"),
        Index("consultations_created_at_idx", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID | None]  # None — общий вопрос без компании
    title: Mapped[str] = mapped_column(String(255))
    # Текущая стратегия развития; история выбора — в ConsultationMessage.strategy
    strategy: Mapped[Strategy | None] = mapped_column(str_enum(Strategy))


class ConsultationMessage(CoreBase):
    """Строка журнала консультации. Не меняется после записи, поэтому без updated_at."""

    __tablename__ = "consultation_messages"
    __table_args__ = (
        CheckConstraint(check_in("role", MessageRole), name="role_valid"),
        CheckConstraint(check_in("strategy", Strategy), name="strategy_valid"),
        CheckConstraint("latency_ms >= 0", name="latency_not_negative"),
        Index("consultation_messages_consultation_id_created_at_idx", "consultation_id", "created_at"),
        # Журнал растёт по времени: BRIN дешевле B-tree для выборок «за период» (в SQLite — обычный)
        Index("consultation_messages_created_at_brin_idx", "created_at", postgresql_using="brin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    consultation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("consultations.id", ondelete="CASCADE"))
    role: Mapped[MessageRole] = mapped_column(str_enum(MessageRole))
    content: Mapped[str] = mapped_column(Text)
    strategy: Mapped[Strategy | None] = mapped_column(str_enum(Strategy))  # у выбора стратегии кнопкой
    agent: Mapped[str | None] = mapped_column(String(32))  # кто ответил: stub_v0 или ml_model
    latency_ms: Mapped[int | None]  # время ответа ассистента
    # Данные для интерфейса: извлечённые параметры, карточки подбора
    payload: Mapped[dict | None] = mapped_column(JsonType)
    # Время ставит приложение (с микросекундами): now() в БД одинаков внутри транзакции,
    # а сообщения пользователя и ассистента должны строго упорядочиваться
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class RecommendationRun(CoreBase):
    """Подбор, показанный в ответе ассистента: с какими параметрами клиент искал кредит."""

    __tablename__ = "recommendation_runs"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("term_months BETWEEN 1 AND 360", name="term_range"),
        CheckConstraint(check_in("purpose", CreditPurpose), name="purpose_valid"),
        Index("recommendation_runs_purpose_created_at_idx", "purpose", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("consultation_messages.id", ondelete="CASCADE"), unique=True
    )
    amount: Mapped[int] = mapped_column(BigInteger)
    term_months: Mapped[int]
    purpose: Mapped[CreditPurpose] = mapped_column(str_enum(CreditPurpose))
    has_collateral: Mapped[bool]
    scorer: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class RecommendationItem(CoreBase):
    """Продукт подбора на своём месте. product_id ведёт в БД catalog — без внешнего ключа."""

    __tablename__ = "recommendation_items"
    __table_args__ = (
        CheckConstraint("rank >= 1", name="rank_positive"),
        CheckConstraint("approval_probability BETWEEN 0 AND 1", name="probability_range"),
        Index("recommendation_items_product_id_idx", "product_id"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("recommendation_runs.id", ondelete="CASCADE"), primary_key=True
    )
    rank: Mapped[int] = mapped_column(SmallInteger, primary_key=True)  # 1 — лучший
    product_id: Mapped[uuid.UUID]
    product_slug: Mapped[str] = mapped_column(String(64))  # снимок на момент подбора
    score: Mapped[float]
    approval_probability: Mapped[float]
    estimated_rate: Mapped[float]
    monthly_payment: Mapped[int] = mapped_column(BigInteger)
