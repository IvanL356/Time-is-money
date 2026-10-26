"""Изоляция данных: чужой пользователь не может ни прочитать, ни изменить, ни удалить компанию
и её консультации. Проверка в трёх местах: правило доступа в API, запросы с owner_id,
внешний ключ в БД."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import core_engine

NOT_FOUND = {"code": "company_not_found", "detail": "Компания не найдена"}


async def test_foreign_company_is_invisible(stranger: AsyncClient, companies: dict):
    company = companies["Кофейня «Зерно»"]
    assert (await stranger.get("/api/v1/companies")).json() == []

    reads = [f"/api/v1/companies/{company['id']}", f"/api/v1/companies/{company['id']}/finances"]
    for path in reads:
        resp = await stranger.get(path)
        assert (resp.status_code, resp.json()) == (404, NOT_FOUND), path


async def test_foreign_company_cannot_be_changed_or_deleted(
    stranger: AsyncClient, demo_client: AsyncClient, companies: dict
):
    company = companies["ООО «СтройДом»"]
    url = f"/api/v1/companies/{company['id']}"

    resp = await stranger.patch(url, json={"name": "Захват"})
    assert (resp.status_code, resp.json()) == (404, NOT_FOUND)
    resp = await stranger.delete(url)
    assert (resp.status_code, resp.json()) == (404, NOT_FOUND)

    # У владельца всё на месте
    owned = (await demo_client.get(url)).json()
    assert (owned["name"], owned["activity"]) == (company["name"], company["activity"])


async def test_foreign_company_cannot_be_used_for_recommendations(stranger: AsyncClient, companies: dict):
    company = companies["ООО «СтройДом»"]
    resp = await stranger.post(
        f"/api/v1/companies/{company['id']}/recommendations",
        json={"amount": 3_000_000, "term_months": 24, "purpose": "working_capital"},
    )
    assert (resp.status_code, resp.json()) == (404, NOT_FOUND)


async def test_foreign_company_cannot_be_used_for_consultation(stranger: AsyncClient, companies: dict):
    resp = await stranger.post("/api/v1/consultations", json={"company_id": companies["Магазин «Уют»"]["id"]})
    assert (resp.status_code, resp.json()) == (404, NOT_FOUND)


async def test_foreign_consultation_is_invisible(
    stranger: AsyncClient, demo_client: AsyncClient, companies: dict
):
    consultation = (
        await demo_client.post(
            "/api/v1/consultations", json={"company_id": companies["Кофейня «Зерно»"]["id"]}
        )
    ).json()
    url = f"/api/v1/consultations/{consultation['id']}"
    await demo_client.post(f"{url}/messages", json={"content": "Нужно 2 млн на закупку"})

    assert consultation["id"] not in [c["id"] for c in (await stranger.get("/api/v1/consultations")).json()]
    attempts = [
        stranger.get(url),
        stranger.get(f"{url}/messages"),
        stranger.post(f"{url}/messages", json={"content": "Покажи чужую переписку"}),
        stranger.post(f"{url}/strategy", json={"strategy": "growth"}),
    ]
    for attempt in attempts:
        resp = await attempt
        assert (resp.status_code, resp.json()["code"]) == (404, "consultation_not_found")
    # В историю владельца ничего не добавилось
    assert len((await demo_client.get(f"{url}/messages")).json()) == 2


async def test_same_company_name_for_different_owners(stranger: AsyncClient):
    resp = await stranger.post(
        "/api/v1/companies", json={"legal_form": "ip", "name": "Кофейня «Зерно»", "activity": "Кофейня"}
    )
    assert resp.status_code == 201, "названия уникальны только у одного владельца"


async def test_database_rejects_consultation_about_foreign_company(stranger: AsyncClient, companies: dict):
    """Даже если код ошибётся, база не даст записать консультацию о чужой компании."""
    stranger_id = (await stranger.get("/api/v1/auth/me")).json()["id"]
    foreign_company = companies["Кофейня «Зерно»"]["id"]
    row = {
        "id": uuid.uuid4().hex,
        "user_id": uuid.UUID(stranger_id).hex,
        "company_id": uuid.UUID(foreign_company).hex,
        "title": "Обход проверки",
    }
    insert = text(
        "INSERT INTO consultations (id, user_id, company_id, title) "
        "VALUES (:id, :user_id, :company_id, :title)"
    )
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            await connection.execute(insert, row)


async def test_deleting_company_removes_its_consultations(auth_client: AsyncClient):
    company = (
        await auth_client.post(
            "/api/v1/companies", json={"legal_form": "ooo", "name": "Временная", "activity": "Торговля"}
        )
    ).json()
    consultation = (
        await auth_client.post("/api/v1/consultations", json={"company_id": company["id"]})
    ).json()
    general = (await auth_client.post("/api/v1/consultations", json={})).json()

    assert (await auth_client.delete(f"/api/v1/companies/{company['id']}")).status_code == 204
    remaining = [c["id"] for c in (await auth_client.get("/api/v1/consultations")).json()]
    assert remaining == [general["id"]], "консультация о компании удалена, общая осталась"
    assert (await auth_client.get(f"/api/v1/consultations/{consultation['id']}")).status_code == 404
