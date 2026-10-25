"""Гостевая сессия вместо регистрации: токен без тела запроса, 401 — сигнал фронту завести новую."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import text

from app.core.database import core_engine
from tests.conftest import guest_session


async def test_guest_session_is_created_without_body(client: AsyncClient):
    resp = await client.post("/assistant/guest-session")
    assert resp.status_code == 201
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert len(body["access_token"]) >= 40
    assert body["expires_at"].endswith("Z")
    expires_at = datetime.fromisoformat(body["expires_at"])
    assert timedelta(hours=23) < expires_at - datetime.now(UTC) <= timedelta(hours=24)

    # Каждая сессия — своя: два вызова дают разные токены
    assert body["access_token"] != await guest_session(client)


async def test_only_token_hash_is_stored(client: AsyncClient):
    token = await guest_session(client)
    async with core_engine.connect() as connection:
        hashes = {row[0] for row in await connection.execute(text("SELECT token_hash FROM guest_sessions"))}
    assert hashlib.sha256(token.encode()).hexdigest() in hashes
    assert token not in hashes


async def test_chats_require_guest_session(client: AsyncClient):
    for method, path in (("get", "/assistant/chats"), ("post", "/assistant/chats")):
        resp = await client.request(method, path, json={})
        assert resp.status_code == 401, path
        assert resp.json()["code"] == "guest_session_required"
        assert resp.headers["www-authenticate"] == "Bearer"


async def test_unknown_token_is_rejected(client: AsyncClient):
    resp = await client.get("/assistant/chats", headers={"Authorization": "Bearer not-a-session"})
    assert (resp.status_code, resp.json()["code"]) == (401, "invalid_guest_session")


async def test_expired_session_is_rejected(guest: AsyncClient):
    assert (await guest.get("/assistant/chats")).status_code == 200
    token_hash = hashlib.sha256(guest.headers["Authorization"].removeprefix("Bearer ").encode()).hexdigest()
    async with core_engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE guest_sessions SET expires_at = '2026-01-01 00:00:00.000000' WHERE token_hash = :hash"
            ),
            {"hash": token_hash},
        )
    resp = await guest.get("/assistant/chats")
    assert (resp.status_code, resp.json()["code"]) == (401, "invalid_guest_session")


async def test_frontend_recovery_after_401(client: AsyncClient):
    """Сценарий recovery из фронтенда: 401 → новая сессия → новый чат → то же сообщение."""
    stale = {"Authorization": f"Bearer {uuid.uuid4().hex}"}
    assert (
        await client.post("/assistant/chats", json={"company_id": "cafe"}, headers=stale)
    ).status_code == 401

    fresh = {"Authorization": f"Bearer {await guest_session(client)}"}
    chat = await client.post("/assistant/chats", json={"company_id": "cafe"}, headers=fresh)
    assert chat.status_code == 201
    resp = await client.post(
        f"/assistant/chats/{chat.json()['id']}/messages", json={"content": "Нужен кредит"}, headers=fresh
    )
    assert resp.status_code == 200
    assert resp.json()["assistant_message"]["content"]


async def test_registration_api_is_gone(client: AsyncClient):
    for path in ("/api/auth/register", "/api/auth/login"):
        resp = await client.post(path, json={})
        assert (resp.status_code, resp.json()["code"]) == (404, "path_not_found"), path


async def test_health_and_ready(client: AsyncClient):
    assert (await client.get("/health")).json()["status"] == "ok"
    resp = await client.get("/ready")
    assert resp.status_code == 200
    assert resp.json()["checks"] == {"core_db": True, "catalog_db": True}
