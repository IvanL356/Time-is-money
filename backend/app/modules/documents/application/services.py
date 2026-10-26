"""Документы заявки. Фасад для модуля заявок: он проверяет доступ к заявке, а этот модуль —
сам файл (тип, размер, хеш). Содержимое — в БД (docs/assumptions.md, A17)."""

import hashlib
import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.domain.constants import (
    ALLOWED_CONTENT_TYPES,
    BANK_KINDS,
    CLIENT_KINDS,
    MAX_DOCUMENT_BYTES,
    DocumentOrigin,
)
from app.modules.documents.domain.errors import (
    DocumentKindNotAllowed,
    DocumentNotDeletable,
    DocumentNotFound,
    DocumentsChanged,
    DocumentTooLarge,
    EmptyDocument,
    UnsupportedDocumentType,
)
from app.modules.documents.domain.values import DocumentInfo, NewDocument
from app.modules.documents.infrastructure import repository
from app.modules.documents.infrastructure.models import Document


def check_upload(document: NewDocument) -> None:
    """Проверки файла до записи — понятной ошибкой, а не отказом БД."""
    if document.origin == DocumentOrigin.CLIENT and document.kind not in CLIENT_KINDS:
        raise DocumentKindNotAllowed()
    if document.content_type not in ALLOWED_CONTENT_TYPES:
        raise UnsupportedDocumentType()
    if not document.content:
        raise EmptyDocument()
    if len(document.content) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLarge()


def add_document(session: AsyncSession, application_id: uuid.UUID, document: NewDocument) -> Document:
    """Добавляет документ в сессию; сохранит его сценарий заявки вместе со своими изменениями."""
    check_upload(document)
    row = Document(
        id=uuid.uuid4(),
        application_id=application_id,
        kind=document.kind,
        origin=document.origin,
        title=document.title,
        file_name=document.file_name,
        content_type=document.content_type,
        size_bytes=len(document.content),
        sha256=hashlib.sha256(document.content).hexdigest(),
        content=document.content,
        uploaded_by_id=document.uploaded_by_id,
    )
    repository.add(session, row)
    return row


async def list_documents(session: AsyncSession, application_id: uuid.UUID) -> list[DocumentInfo]:
    return [
        DocumentInfo.model_validate(row)
        for row in await repository.list_for_application(session, application_id)
    ]


async def get_document(
    session: AsyncSession, application_id: uuid.UUID, document_id: uuid.UUID
) -> tuple[DocumentInfo, bytes]:
    row = await repository.get(session, application_id, document_id)
    if row is None:
        raise DocumentNotFound()
    return DocumentInfo.model_validate(row), row.content


async def delete_client_document(
    session: AsyncSession, application_id: uuid.UUID, document_id: uuid.UUID
) -> DocumentInfo:
    """Удалить файл, загруженный клиентом. Документы банка (договор, график) не удаляются.
    Сохраняет модуль заявок — вместе с записью аудита."""
    row = await repository.get(session, application_id, document_id)
    if row is None:
        raise DocumentNotFound()
    if row.origin != DocumentOrigin.CLIENT:
        raise DocumentNotDeletable()
    info = DocumentInfo.model_validate(row)
    await repository.delete(session, row)
    return info


def simulated_signature(sha256: str, signer_id: uuid.UUID, signed_at: datetime) -> str:
    """Имитация электронной подписи: хеш документа, подписанта и времени. В продакшене здесь —
    квалифицированная ЭП через удостоверяющий центр (docs/assumptions.md, A15)."""
    return hashlib.sha256(f"{sha256}:{signer_id}:{signed_at.isoformat()}".encode()).hexdigest()


async def sign_bank_documents(
    session: AsyncSession,
    application_id: uuid.UUID,
    signer_id: uuid.UUID,
    expected_hashes: set[str] | None,
    signed_at: datetime,
) -> list[DocumentInfo]:
    """Подписать документы банка — ровно те, что видел клиент: хеши должны совпасть, иначе
    409 documents_changed; None — текущие версии (клиент не передал хеши). Сохраняет сценарий
    заявки вместе со сменой статуса."""
    rows = [
        row
        for row in await repository.list_for_application(session, application_id)
        if row.origin == DocumentOrigin.BANK and row.kind in BANK_KINDS
    ]
    if not rows or (expected_hashes is not None and {row.sha256 for row in rows} != expected_hashes):
        raise DocumentsChanged()
    for row in rows:
        row.signed_at, row.signed_by_id = signed_at, signer_id
        row.signature = simulated_signature(row.sha256, signer_id, signed_at)
    return [DocumentInfo.model_validate(row) for row in rows]
