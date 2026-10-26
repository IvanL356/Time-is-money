import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, SmallInteger, String, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, JsonType, check_in, str_enum, utcnow
from app.modules.scoring.domain.constants import MAX_SCORE, RiskGrade


class ScoringResult(CoreBase):
    """Оценка риска по заявке — только риск, без решения о выдаче (его принимает модуль decisions).

    Хранит версию и хеш набора правил: любую оценку можно воспроизвести и объяснить."""

    __tablename__ = "scoring_results"
    __table_args__ = (
        CheckConstraint(f"score BETWEEN 0 AND {MAX_SCORE}", name="score_range"),
        CheckConstraint(check_in("risk_grade", RiskGrade), name="risk_grade_valid"),
        Index("scoring_results_application_id_created_at_idx", "application_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    ruleset_version: Mapped[str] = mapped_column(String(32))  # например scoring-v1
    ruleset_hash: Mapped[str] = mapped_column(String(64))  # sha256 файла правил
    score: Mapped[int] = mapped_column(SmallInteger)  # 0…1000: чем больше, тем ниже риск
    risk_grade: Mapped[RiskGrade] = mapped_column(str_enum(RiskGrade))
    # Вклад каждого фактора: [{code, title, value, points, explanation}] — для объяснения клиенту
    factors: Mapped[list] = mapped_column(JsonType)
    is_partial: Mapped[bool] = mapped_column(default=False, server_default=false())  # не все источники
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
