from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.infrastructure.models import AuditRecord

# Номер блокировки цепочки в PostgreSQL: записи журнала добавляются строго по одной,
# иначе две транзакции прочитали бы один и тот же «последний хеш» и цепочка разветвилась
CHAIN_LOCK = 0x61756469  # «audi»


async def lock_chain(session: AsyncSession) -> None:
    """До конца транзакции — только эта транзакция дописывает журнал. SQLite и так пишет по одному."""
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": CHAIN_LOCK})


async def last_hash(session: AsyncSession) -> str | None:
    return await session.scalar(select(AuditRecord.hash).order_by(AuditRecord.id.desc()).limit(1))


def add(session: AsyncSession, record: AuditRecord) -> None:
    session.add(record)


async def page(
    session: AsyncSession,
    *,
    entity_type: str | None,
    entity_id: str | None,
    action: str | None,
    before_id: int | None,
    limit: int,
) -> list[AuditRecord]:
    query = select(AuditRecord)
    if entity_type:
        query = query.where(AuditRecord.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditRecord.entity_id == entity_id)
    if action:
        query = query.where(AuditRecord.action.startswith(action))  # «application.» — все действия с заявкой
    if before_id:
        query = query.where(AuditRecord.id < before_id)
    return list(await session.scalars(query.order_by(AuditRecord.id.desc()).limit(limit)))


async def batch_after(session: AsyncSession, after_id: int, size: int) -> list[AuditRecord]:
    """Для проверки цепочки — то, что лежит в БД сейчас, а не копии записей из памяти сессии."""
    query = select(AuditRecord).where(AuditRecord.id > after_id).order_by(AuditRecord.id).limit(size)
    return list(await session.scalars(query.execution_options(populate_existing=True)))
