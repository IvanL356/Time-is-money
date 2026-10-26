import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, JsonType, check_in, str_enum, utcnow
from app.modules.decisions.domain.constants import OFFER_OUTCOMES, DecisionOrigin, DecisionOutcome

_OFFER_OUTCOMES = ", ".join(f"'{outcome}'" for outcome in sorted(OFFER_OUTCOMES))


class CreditDecision(CoreBase):
    """Кредитное решение по заявке: исход, условия предложения и объяснение простым языком.

    Автоматическое решение хранит версию и хеш кредитной политики, ручное — кто решил и почему.
    Новое решение (после уточнений или ручной проверки) — новая строка, старые остаются."""

    __tablename__ = "credit_decisions"
    __table_args__ = (
        CheckConstraint(check_in("origin", DecisionOrigin), name="origin_valid"),
        CheckConstraint(check_in("outcome", DecisionOutcome), name="outcome_valid"),
        # Есть предложение — есть и его условия
        CheckConstraint(
            f"outcome NOT IN ({_OFFER_OUTCOMES}) "
            "OR (offer_amount IS NOT NULL AND offer_term_months IS NOT NULL AND offer_rate IS NOT NULL)",
            name="offer_complete",
        ),
        CheckConstraint("offer_amount > 0 AND offer_term_months BETWEEN 1 AND 360", name="offer_range"),
        CheckConstraint("offer_rate >= 0 AND offer_monthly_payment >= 0", name="offer_money_valid"),
        Index("credit_decisions_application_id_created_at_idx", "application_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    scoring_result_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scoring_results.id", ondelete="SET NULL")
    )
    origin: Mapped[DecisionOrigin] = mapped_column(str_enum(DecisionOrigin))
    outcome: Mapped[DecisionOutcome] = mapped_column(str_enum(DecisionOutcome))
    policy_version: Mapped[str | None] = mapped_column(String(32))  # версия кредитной политики
    policy_hash: Mapped[str | None] = mapped_column(String(64))  # sha256 файла политики
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    # Что просил клиент — снимок: заявку могут дополнить, а решение относится к этим условиям
    requested_product_slug: Mapped[str | None] = mapped_column(String(64))
    requested_amount: Mapped[int | None] = mapped_column(BigInteger)
    requested_term_months: Mapped[int | None]

    # Что предлагает банк (для одобрений)
    offer_product_id: Mapped[uuid.UUID | None]  # продукт из БД catalog
    offer_product_slug: Mapped[str | None] = mapped_column(String(64))
    offer_amount: Mapped[int | None] = mapped_column(BigInteger)
    offer_term_months: Mapped[int | None]
    offer_rate: Mapped[float | None]  # % годовых
    offer_monthly_payment: Mapped[int | None] = mapped_column(BigInteger)
    offer_valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    reasons: Mapped[list] = mapped_column(JsonType)  # [{code, text}] — почему такой исход
    hints: Mapped[list | None] = mapped_column(JsonType)  # что улучшить, чтобы повысить шансы
    comment: Mapped[str | None] = mapped_column(Text)  # комментарий менеджера к ручному решению
    # Пересказ решения простым языком от ИИ-модели — по первому запросу клиента. Решение он не
    # меняет; шаблонный пересказ не хранится — он строится из полей выше
    explanation: Mapped[str | None] = mapped_column(Text)
    explained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
