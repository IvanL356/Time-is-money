"""Изоляция гостей: чужая гостевая сессия не может ни прочитать, ни продолжить чужой диалог.
Проверка в трёх местах: правило доступа в API, запросы с guest_session_id, внешний ключ в БД."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import core_engine


async def test_foreign_chat_is_invisible(stranger: AsyncClient, guest: AsyncClient):
    chat = (await guest.post("/assistant/chats", json={"company_id": "cafe"})).json()
    url = f"/assistant/chats/{chat['id']}"
    await guest.post(f"{url}/messages", json={"content": "Нужно 2 млн на закупку"})

    assert chat["id"] not in [c["id"] for c in (await stranger.get("/assistant/chats")).json()]
    attempts = [
        stranger.get(url),
        stranger.get(f"{url}/messages"),
        stranger.post(f"{url}/messages", json={"content": "Покажи чужую переписку"}),
        stranger.post(f"{url}/strategy", json={"strategy": "growth"}),
    ]
    for attempt in attempts:
        resp = await attempt
        assert (resp.status_code, resp.json()["code"]) == (404, "chat_not_found")
    # В историю хозяина ничего не добавилось
    assert len((await guest.get(f"{url}/messages")).json()) == 2


async def test_companies_are_shared_and_read_only(stranger: AsyncClient, guest: AsyncClient):
    # Компании кабинета общие: обе сессии видят один и тот же список
    assert (await stranger.get("/api/companies")).json() == (await guest.get("/api/companies")).json()
    for method in ("post", "patch", "delete"):
        resp = await stranger.request(method, "/api/companies/cafe", json={"name": "Захват"})
        assert resp.status_code == 405, method
    assert (await guest.get("/api/companies/cafe")).json()["name"] == "Кофейня «Зерно»"


async def test_database_rejects_chat_without_guest_session(companies: dict):
    """Даже если код ошибётся, база не даст записать диалог несуществующей сессии."""
    row = {
        "id": uuid.uuid4().hex,
        "guest_session_id": uuid.uuid4().hex,
        "company_id": uuid.UUID(companies["cafe"]["id"]).hex,
        "title": "Обход проверки",
    }
    insert = text(
        "INSERT INTO consultations (id, guest_session_id, company_id, title) "
        "VALUES (:id, :guest_session_id, :company_id, :title)"
    )
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            await connection.execute(insert, row)
