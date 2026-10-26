"""Записи аудита, которые ждут сохранения вместе с изменением, — в session.info.

Откат транзакции отбрасывает и их. Сохранить изменение, оставив записи несохранёнными, нельзя:
commit с ними падает — так ни один переход заявки не пройдёт мимо журнала.
"""

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

PENDING = "audit_pending"


def pending(session) -> list:
    return session.info.setdefault(PENDING, [])


def take_pending(session) -> list:
    return session.info.pop(PENDING, None) or []


@event.listens_for(Session, "after_soft_rollback")
def _drop_on_rollback(session: Session, _previous: SessionTransaction) -> None:
    session.info.pop(PENDING, None)


@event.listens_for(Session, "before_commit")
def _refuse_commit_without_audit(session: Session) -> None:
    if session.info.get(PENDING):
        raise RuntimeError(
            "Записи аудита не сохранены: сохраняйте изменение через audit.write_pending (workflow.commit)"
        )
