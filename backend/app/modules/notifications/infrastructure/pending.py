"""Уведомления, которые ждут сохранения вместе с изменением, — в session.info: откат их отбрасывает."""

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

PENDING = "notifications_pending"


def pending(session) -> list:
    return session.info.setdefault(PENDING, [])


def take_pending(session) -> list:
    return session.info.pop(PENDING, None) or []


@event.listens_for(Session, "after_soft_rollback")
def _drop_on_rollback(session: Session, _previous: SessionTransaction) -> None:
    session.info.pop(PENDING, None)
