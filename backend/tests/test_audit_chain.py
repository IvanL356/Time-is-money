"""Цепочка хешей журнала аудита: подмена, удаление или перестановка записи видны."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

from app.modules.audit.domain.chain import ChainLink, canonical_time, find_break, record_hash
from app.modules.audit.domain.constants import GENESIS_HASH


def build_chain(*events: dict) -> list[ChainLink]:
    links, prev = [], GENESIS_HASH
    for number, fields in enumerate(events, start=1):
        digest = record_hash(prev, fields)
        links.append(ChainLink(id=number, prev_hash=prev, hash=digest, fields=fields))
        prev = digest
    return links


EVENTS = (
    {"action": "application.submit", "entity_id": "A-1", "data": {"to": "submitted"}},
    {"action": "application.approve", "entity_id": "A-1", "data": {"policy": "credit-policy-v1"}},
    {"action": "application.sign", "entity_id": "A-1", "data": None},
)


def test_intact_chain():
    assert find_break(build_chain(*EVENTS)) is None
    assert find_break([]) is None


def test_changed_record_is_detected():
    chain = build_chain(*EVENTS)
    chain[1] = replace(chain[1], fields={**chain[1].fields, "data": {"policy": "подменили"}})
    assert find_break(chain) == 2


def test_deleted_record_is_detected():
    chain = build_chain(*EVENTS)
    assert find_break([chain[0], chain[2]]) == 3


def test_recomputed_record_breaks_next_one():
    """Злоумышленник пересчитал хеш изменённой записи — тогда не сходится следующая."""
    chain = build_chain(*EVENTS)
    forged_fields = {**chain[1].fields, "data": {"policy": "подменили"}}
    chain[1] = replace(chain[1], fields=forged_fields, hash=record_hash(chain[1].prev_hash, forged_fields))
    assert find_break(chain) == 3


def test_hash_does_not_depend_on_key_order_or_time_zone():
    moment = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    moscow = moment.astimezone(timezone(timedelta(hours=3)))
    assert canonical_time(moment) == canonical_time(moscow) == canonical_time(moment.replace(tzinfo=None))
    assert record_hash(GENESIS_HASH, {"a": 1, "b": 2}) == record_hash(GENESIS_HASH, {"b": 2, "a": 1})
