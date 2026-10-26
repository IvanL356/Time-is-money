"""Цепочка хешей журнала аудита: каждая запись хранит хеш предыдущей и свой.

Хеш записи = sha256(хеш предыдущей + каноничный JSON её полей). Изменить или удалить запись
в середине незаметно нельзя: у неё и у всех следующих перестанут сходиться хеши. База
дополнительно запрещает UPDATE и DELETE триггером — это два независимых рубежа.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.modules.audit.domain.constants import GENESIS_HASH


def canonical_time(value: datetime) -> str:
    """Время в одном виде при записи и при проверке: SQLite отдаёт его без пояса, PostgreSQL — с поясом."""
    value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return value.isoformat(timespec="microseconds")


def canonical_json(fields: Mapping[str, Any]) -> bytes:
    return json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()


def record_hash(prev_hash: str, fields: Mapping[str, Any]) -> str:
    return hashlib.sha256(prev_hash.encode() + b"\n" + canonical_json(fields)).hexdigest()


@dataclass(frozen=True)
class ChainLink:
    id: int
    prev_hash: str
    hash: str
    fields: Mapping[str, Any]  # всё, что входит в хеш, — без id, prev_hash и hash


def find_break(links: Iterable[ChainLink], start: str = GENESIS_HASH) -> int | None:
    """id первой записи, на которой цепочка не сходится; None — журнал цел. Записи — по id;
    start — хеш записи перед первой из links (журнал проверяют частями)."""
    expected_prev = start
    for link in links:
        if link.prev_hash != expected_prev or link.hash != record_hash(link.prev_hash, link.fields):
            return link.id
        expected_prev = link.hash
    return None
