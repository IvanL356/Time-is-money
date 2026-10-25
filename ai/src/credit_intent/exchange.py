"""Backend envelopes and durable, bounded idempotency for model requests."""

from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MLRequest(BaseModel):
    """The HTTP/file envelope used by the backend's ML transport."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=200)
    task: Literal["chat", "score"]
    created_at: datetime
    payload: dict[str, Any]

    @field_validator("request_id")
    @classmethod
    def nonblank_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("request_id must not be blank")
        return value


class MLResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    status: Literal["ok", "error"] = "ok"
    payload: dict[str, Any] | None = None
    error: str | None = None


class RequestConflict(Exception):
    """A request ID was reused for a different task or payload."""


class RequestInProgress(Exception):
    """Another worker owns this request, or this worker lost its lease."""


class ExchangeStore:
    """Claim requests briefly in SQLite; run models without holding a transaction.

    A worker crash leaves a lease that another worker may reclaim after expiry.
    Leases must exceed the configured model timeout. Completed responses are kept
    for ``retention_seconds``; idempotency is guaranteed during that window.
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        lease_seconds: float = 180,
        retention_seconds: float = 86400,
        busy_timeout_seconds: float = 5,
    ) -> None:
        for name, value in (
            ("lease_seconds", lease_seconds),
            ("retention_seconds", retention_seconds),
            ("busy_timeout_seconds", busy_timeout_seconds),
        ):
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        self.path = Path(
            path
            or os.environ.get("CREDIT_EXCHANGE_DB")
            or Path.home() / ".cache" / "alfa-credit-intent" / "exchange.sqlite3"
        ).expanduser()
        self.lease_seconds = lease_seconds
        self.retention_seconds = retention_seconds
        self.busy_timeout_seconds = busy_timeout_seconds
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # SQLite otherwise inherits the process umask, which can expose chat data.
        descriptor = os.open(
            self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600
        )
        try:
            os.fchmod(descriptor, 0o600)
        finally:
            os.close(descriptor)
        with self._connection() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS exchanges (
                    request_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    lease_until REAL NOT NULL,
                    response TEXT,
                    completed_at REAL
                )"""
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS exchanges_completed ON exchanges(completed_at)"
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            self.path, timeout=self.busy_timeout_seconds, isolation_level=None
        )
        try:
            yield connection
        finally:
            connection.close()

    def run(
        self, envelope: MLRequest, handler: Callable[[MLRequest], dict[str, Any]]
    ) -> MLResponse:
        encoded = json.dumps(
            {"task": envelope.task, "payload": envelope.payload},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        fingerprint = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        owner = secrets.token_hex(16)
        now = time.time()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                connection.execute(
                    "DELETE FROM exchanges WHERE completed_at < ? "
                    "OR (response IS NULL AND lease_until < ?)",
                    (now - self.retention_seconds, now - self.retention_seconds),
                )
                row = connection.execute(
                    "SELECT fingerprint, lease_until, response FROM exchanges WHERE request_id = ?",
                    (envelope.request_id,),
                ).fetchone()
                if row is not None:
                    if row[0] != fingerprint:
                        raise RequestConflict(
                            "request_id already belongs to another request"
                        )
                    if row[2] is not None:
                        response = MLResponse.model_validate_json(row[2])
                        connection.commit()
                        return response
                    if row[1] > now:
                        raise RequestInProgress("request is being processed")
                    connection.execute(
                        "UPDATE exchanges SET owner = ?, lease_until = ? WHERE request_id = ?",
                        (owner, now + self.lease_seconds, envelope.request_id),
                    )
                else:
                    connection.execute(
                        "INSERT INTO exchanges(request_id, fingerprint, owner, lease_until) "
                        "VALUES (?, ?, ?, ?)",
                        (
                            envelope.request_id,
                            fingerprint,
                            owner,
                            now + self.lease_seconds,
                        ),
                    )
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

        try:
            payload = handler(envelope)
            response = MLResponse(request_id=envelope.request_id, payload=payload)
            # Persist precisely the JSON representation returned on the first call.
            serialized = json.dumps(
                response.model_dump(mode="json"),
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            )
            with self._connection() as connection:
                updated = connection.execute(
                    "UPDATE exchanges SET response = ?, completed_at = ? "
                    "WHERE request_id = ? AND owner = ? AND response IS NULL",
                    (serialized, time.time(), envelope.request_id, owner),
                ).rowcount
                if updated != 1:
                    raise RequestInProgress(
                        "request lease was reclaimed by another worker"
                    )
            return MLResponse.model_validate_json(serialized)
        except BaseException:
            # A retry can recover transient failures, without deleting another
            # worker's claim when our lease was reclaimed in the meantime.
            with self._connection() as connection:
                connection.execute(
                    "DELETE FROM exchanges WHERE request_id = ? AND owner = ? AND response IS NULL",
                    (envelope.request_id, owner),
                )
            raise
