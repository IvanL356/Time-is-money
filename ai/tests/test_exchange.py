"""The backend may resend the same envelope after a transport timeout."""

import multiprocessing
import os
import sqlite3
import stat
from datetime import UTC, datetime
from threading import Event, Thread

import pytest
from pydantic import ValidationError

from credit_intent.exchange import (
    ExchangeStore,
    MLRequest,
    RequestConflict,
    RequestInProgress,
)


def request(**changes):
    values = {
        "request_id": "backend-request-1",
        "task": "chat",
        "created_at": datetime(2026, 10, 19, tzinfo=UTC),
        "payload": {"message": "Подбери кредит", "amount": 1000000},
    }
    values.update(changes)
    return MLRequest(**values)


def _process_request(path, ready, release):
    store = ExchangeStore(path)

    def handler(envelope):
        ready.set()
        if not release.wait(timeout=10):
            raise TimeoutError("parent did not release worker")
        return {"content": "Реальный ответ", "products": ["product-1"]}

    store.run(request(), handler)


def test_completed_response_survives_process_restart(tmp_path):
    path = tmp_path / "exchange.sqlite3"
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    process = context.Process(target=_process_request, args=(path, ready, release))
    process.start()
    try:
        assert ready.wait(timeout=10)
        # A second process/connection must not execute the same model call.
        with pytest.raises(RequestInProgress):
            ExchangeStore(path).run(
                request(), lambda _: pytest.fail("duplicate model call")
            )
        release.set()
        process.join(timeout=10)
        assert process.exitcode == 0
        replay = ExchangeStore(path).run(
            request(), lambda _: pytest.fail("replayed model call")
        )
        assert replay.model_dump() == {
            "request_id": "backend-request-1",
            "status": "ok",
            "payload": {"content": "Реальный ответ", "products": ["product-1"]},
            "error": None,
        }
    finally:
        release.set()
        if process.is_alive():
            process.terminate()
        process.join(timeout=5)


def test_created_at_and_payload_key_order_do_not_change_identity(tmp_path):
    store = ExchangeStore(tmp_path / "exchange.sqlite3")
    original = store.run(request(), lambda _: {"answer": "Получено"})
    replay = store.run(
        request(
            created_at=datetime(2026, 10, 20, tzinfo=UTC),
            payload={"amount": 1000000, "message": "Подбери кредит"},
        ),
        lambda _: pytest.fail("created_at changed request identity"),
    )
    assert replay.model_dump_json() == original.model_dump_json()


@pytest.mark.parametrize("changes", [{"payload": {"amount": 2}}, {"task": "score"}])
def test_reusing_id_for_different_request_conflicts(tmp_path, changes):
    store = ExchangeStore(tmp_path / "exchange.sqlite3")
    store.run(request(), lambda _: {"answer": "first"})
    with pytest.raises(RequestConflict):
        store.run(request(**changes), lambda _: pytest.fail("conflicting call"))


def test_conflicting_payload_is_rejected_during_processing(tmp_path):
    store = ExchangeStore(tmp_path / "exchange.sqlite3")

    def handler(_):
        with pytest.raises(RequestConflict):
            ExchangeStore(store.path).run(
                request(payload={"message": "different"}),
                lambda _: pytest.fail("conflicting call"),
            )
        return {"answer": "original"}

    assert store.run(request(), handler).payload == {"answer": "original"}


def test_concurrent_duplicate_calls_handler_once(tmp_path):
    path = tmp_path / "exchange.sqlite3"
    entered, release = Event(), Event()
    calls, results, errors = [], [], []

    def handler(_):
        calls.append(1)
        entered.set()
        assert release.wait(timeout=5)
        return {"answer": "one response"}

    def execute():
        try:
            results.append(ExchangeStore(path).run(request(), handler))
        except Exception as exc:  # noqa: BLE001 - surface worker failures in the parent test
            errors.append(exc)

    thread = Thread(target=execute)
    thread.start()
    try:
        assert entered.wait(timeout=5)
        with pytest.raises(RequestInProgress):
            ExchangeStore(path).run(request(), handler)
    finally:
        release.set()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert not errors
    assert len(calls) == len(results) == 1


def test_handler_failure_releases_claim_for_explicit_retry(tmp_path):
    store = ExchangeStore(tmp_path / "exchange.sqlite3")

    def fail(_):
        raise TimeoutError("Gemini timed out")

    with pytest.raises(TimeoutError):
        store.run(request(), fail)
    assert ExchangeStore(store.path).run(
        request(), lambda _: {"answer": "retry"}
    ).payload == {"answer": "retry"}


def test_model_call_holds_no_database_transaction(tmp_path):
    store = ExchangeStore(tmp_path / "exchange.sqlite3")

    def handler(_):
        other = request(request_id="independent-request")
        assert (
            ExchangeStore(store.path)
            .run(other, lambda _: {"answer": "parallel"})
            .payload
        )
        return {"answer": "first"}

    assert store.run(request(), handler).payload == {"answer": "first"}


def test_expired_crash_lease_is_reclaimable(tmp_path, monkeypatch):
    store = ExchangeStore(tmp_path / "exchange.sqlite3", lease_seconds=180)
    monkeypatch.setattr("credit_intent.exchange.time.time", lambda: 1000)

    def crashed(_):
        # Model a killed worker by keeping a processing row but bypassing cleanup.
        raise TimeoutError

    with pytest.raises(TimeoutError):
        store.run(request(), crashed)
    # Obtain a correctly fingerprinted completed row, then simulate a worker crash.
    store.run(request(), lambda _: {"answer": "unused"})
    with sqlite3.connect(store.path) as connection:
        connection.execute(
            "UPDATE exchanges SET owner = 'crashed', response = NULL, "
            "completed_at = NULL, lease_until = 1180"
        )
    monkeypatch.setattr("credit_intent.exchange.time.time", lambda: 1179)
    with pytest.raises(RequestInProgress):
        store.run(request(), lambda _: pytest.fail("lease not expired"))
    monkeypatch.setattr("credit_intent.exchange.time.time", lambda: 1181)
    assert store.run(request(), lambda _: {"answer": "recovered"}).payload == {
        "answer": "recovered"
    }


def test_stale_owner_cannot_overwrite_reclaimed_response(tmp_path, monkeypatch):
    store = ExchangeStore(tmp_path / "exchange.sqlite3", lease_seconds=180)
    now = [1000]
    monkeypatch.setattr("credit_intent.exchange.time.time", lambda: now[0])

    def stale_handler(_):
        now[0] = 1181
        other = ExchangeStore(store.path)
        assert other.run(request(), lambda _: {"answer": "new owner"}).payload
        return {"answer": "stale owner"}

    with pytest.raises(RequestInProgress):
        store.run(request(), stale_handler)
    replay = store.run(request(), lambda _: pytest.fail("completed new response lost"))
    assert replay.payload == {"answer": "new owner"}


def test_completed_entries_expire_after_retention_window(tmp_path, monkeypatch):
    store = ExchangeStore(tmp_path / "exchange.sqlite3", retention_seconds=3600)
    monkeypatch.setattr("credit_intent.exchange.time.time", lambda: 1000)
    store.run(request(), lambda _: {"answer": "old"})
    monkeypatch.setattr("credit_intent.exchange.time.time", lambda: 4601)
    assert store.run(request(), lambda _: {"answer": "fresh"}).payload == {
        "answer": "fresh"
    }
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("SELECT count(*) FROM exchanges").fetchone()[0] == 1


def test_private_database_and_default_path(tmp_path, monkeypatch):
    monkeypatch.setattr("credit_intent.exchange.Path.home", lambda: tmp_path)
    monkeypatch.delenv("CREDIT_EXCHANGE_DB", raising=False)
    store = ExchangeStore()
    assert store.path == tmp_path / ".cache/alfa-credit-intent/exchange.sqlite3"
    if os.name == "nt":
        pytest.skip("Windows has no POSIX permission bits; the file lives in the user profile")
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700


@pytest.mark.parametrize("value", ["", "   ", "x" * 201])
def test_request_id_is_bounded_and_nonblank(value):
    with pytest.raises(ValidationError):
        request(request_id=value)


@pytest.mark.parametrize(
    "option", ["lease_seconds", "retention_seconds", "busy_timeout_seconds"]
)
@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
def test_invalid_store_limits_rejected(tmp_path, option, value):
    with pytest.raises(ValueError):
        ExchangeStore(tmp_path / "exchange.sqlite3", **{option: value})


def test_invalid_handler_payload_can_be_retried(tmp_path):
    store = ExchangeStore(tmp_path / "exchange.sqlite3")
    with pytest.raises(ValidationError):
        store.run(request(), lambda _: "not an object")
    assert store.run(request(), lambda _: {"answer": "valid"}).status == "ok"
