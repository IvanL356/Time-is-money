import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, check_in, str_enum, utcnow
from app.modules.documents.domain.constants import MAX_DOCUMENT_BYTES, DocumentKind, DocumentOrigin


class Document(CoreBase):
    """Документ заявки: загруженный клиентом или сформированный банком. Хеш содержимого
    фиксирует, что именно подписано; подпись в прототипе смоделирована."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(check_in("kind", DocumentKind), name="kind_valid"),
        CheckConstraint(check_in("origin", DocumentOrigin), name="origin_valid"),
        CheckConstraint(f"size_bytes BETWEEN 0 AND {MAX_DOCUMENT_BYTES}", name="size_range"),
        CheckConstraint("signed_at IS NULL OR signature IS NOT NULL", name="signed_has_signature"),
        Index("documents_application_id_created_at_idx", "application_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"))
    kind: Mapped[DocumentKind] = mapped_column(str_enum(DocumentKind))
    origin: Mapped[DocumentOrigin] = mapped_column(str_enum(DocumentOrigin))
    title: Mapped[str] = mapped_column(String(255))
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))  # хеш содержимого
    content: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Имитация электронной подписи: хеш документа, подписанта и времени
    signature: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
