"""Контекст текущего запроса или задачи воркера: идентификатор для логов, аудита и внешних вызовов.

Идентификатор приходит в заголовке X-Request-ID (или создаётся), возвращается в ответе, пишется
в каждую строку лога и в журнал аудита и передаётся мокам внешних источников — по нему
связываются все следы одного действия пользователя.
"""

import re
import uuid
from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._:-]{1,64}")


def new_request_id(incoming: str | None = None) -> str:
    """Свой идентификатор клиента берём, если он безопасен для логов, иначе — новый."""
    if incoming and VALID_REQUEST_ID.fullmatch(incoming):
        return incoming
    return uuid.uuid4().hex


def current_request_id() -> str | None:
    return _request_id.get()


def set_request_id(value: str | None):
    """Возвращает токен для reset — контекст восстанавливается после запроса или задачи."""
    return _request_id.set(value)


def reset_request_id(token) -> None:
    _request_id.reset(token)
