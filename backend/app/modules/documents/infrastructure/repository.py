import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.documents.infrastructure.models import Document


async def list_for_application(session: AsyncSession, application_id: uuid.UUID) -> list[Document]:
    query = select(Document).where(Document.application_id == application_id).order_by(Document.created_at)
    return list(await session.scalars(query))


async def get(session: AsyncSession, application_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
    query = select(Document).where(Document.id == document_id, Document.application_id == application_id)
    return await session.scalar(query)


def add(session: AsyncSession, document: Document) -> None:
    session.add(document)


async def delete(session: AsyncSession, document: Document) -> None:
    await session.delete(document)
