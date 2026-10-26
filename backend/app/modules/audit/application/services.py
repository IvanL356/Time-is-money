"""Журнал аудита — фасад модуля: записать действие, показать журнал, проверить цепочку хешей.

Запись делается в той же транзакции, что и само действие: откатилось действие — нет и записи,
сохранилось — запись есть. Каждая запись хранит хеш предыдущей (domain/chain.py); в PostgreSQL
записи дописываются строго по одной (advisory-блокировка до конца транзакции).
"""

import json

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import current_request_id
from app.core.database import utcnow
from app.modules.audit.domain.chain import ChainLink, canonical_json, canonical_time, find_break, record_hash
from app.modules.audit.domain.constants import GENESIS_HASH
from app.modules.audit.domain.values import AuditEntry, AuditRecordView, ChainCheck
from app.modules.audit.infrastructure import repository
from app.modules.audit.infrastructure.models import AuditRecord
from app.modules.audit.infrastructure.pending import pending, take_pending

VERIFY_BATCH = 1000


def _hash_fields(record: AuditRecord) -> dict:
    """Всё, что входит в хеш записи, — в одном виде при записи и при проверке."""
    return {
        "occurred_at": canonical_time(record.occurred_at),
        "actor": str(record.actor),
        "actor_user_id": str(record.actor_user_id) if record.actor_user_id else None,
        "actor_role": record.actor_role,
        "action": record.action,
        "entity_type": record.entity_type,
        "entity_id": record.entity_id,
        "reason": record.reason,
        "data": record.data,
        "request_id": record.request_id,
    }


def stage(session: AsyncSession, entry: AuditEntry) -> None:
    """Запись сохранится вместе с изменением (write_pending перед commit) или пропадёт при откате."""
    pending(session).append((entry, utcnow(), current_request_id()))


async def write_pending(session: AsyncSession) -> None:
    """Дописать в журнал всё, что накопилось в сессии, — перед её commit."""
    entries = take_pending(session)
    if not entries:
        return
    await repository.lock_chain(session)
    prev = await repository.last_hash(session) or GENESIS_HASH
    for entry, occurred_at, request_id in entries:
        record = AuditRecord(
            occurred_at=occurred_at,
            actor=entry.actor,
            actor_user_id=entry.actor_user_id,
            actor_role=entry.actor_role,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            reason=entry.reason,
            # Данные — в том виде, в каком их вернёт БД: UUID и даты строками, ключи по алфавиту
            data=json.loads(canonical_json(entry.data)) if entry.data is not None else None,
            request_id=request_id,
            prev_hash=prev,
        )
        record.hash = record_hash(prev, _hash_fields(record))
        repository.add(session, record)
        prev = record.hash
    await session.flush()


async def record(session: AsyncSession, entry: AuditEntry) -> None:
    """Записать сразу (в текущей транзакции) — для действий вне сценариев заявки."""
    stage(session, entry)
    await write_pending(session)


async def journal(
    session: AsyncSession,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    before_id: int | None = None,
    limit: int = 100,
) -> list[AuditRecordView]:
    rows = await repository.page(
        session, entity_type=entity_type, entity_id=entity_id, action=action, before_id=before_id, limit=limit
    )
    return [AuditRecordView.model_validate(row) for row in rows]


async def verify(session: AsyncSession) -> ChainCheck:
    """Пересчитать цепочку от первой записи: изменённая, удалённая или вставленная запись видна."""
    checked, after_id, prev = 0, 0, GENESIS_HASH
    while rows := await repository.batch_after(session, after_id, VERIFY_BATCH):
        links = [ChainLink(row.id, row.prev_hash, row.hash, _hash_fields(row)) for row in rows]
        if (broken := find_break(links, start=prev)) is not None:
            checked += sum(1 for link in links if link.id < broken)
            return ChainCheck(
                intact=False, checked=checked, broken_at=broken, last_hash=None, checked_at=utcnow()
            )
        checked, after_id, prev = checked + len(rows), rows[-1].id, rows[-1].hash
    return ChainCheck(
        intact=True, checked=checked, broken_at=None, last_hash=prev if checked else None, checked_at=utcnow()
    )
