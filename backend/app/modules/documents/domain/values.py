import uuid
from datetime import datetime

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.documents.domain.constants import DocumentKind, DocumentOrigin


class DocumentInfo(CustomModel):
    """Документ без содержимого — для списков и проверок полноты заявки."""

    id: uuid.UUID
    application_id: uuid.UUID
    kind: DocumentKind
    origin: DocumentOrigin
    title: str
    file_name: str
    content_type: str
    size_bytes: int
    sha256: str
    signed_at: UtcDatetime | None
    created_at: UtcDatetime


class NewDocument(CustomModel):
    kind: DocumentKind
    origin: DocumentOrigin
    title: str
    file_name: str
    content_type: str
    content: bytes
    uploaded_by_id: uuid.UUID | None = None
    created_at: datetime | None = None
