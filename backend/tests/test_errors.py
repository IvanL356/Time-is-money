from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.main import SpaStaticFiles


async def test_validation_errors_are_readable(client: AsyncClient):
    # Незаполненная форма подбора: сумма 0, пустой срок, цель не выбрана
    draft = {"amount": 0, "term_months": "", "purpose": ""}
    resp = await client.post("/api/companies/build/recommendations", json=draft)

    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "validation_error"
    assert {error["field"] for error in body["errors"]} == {"amount", "term_months", "purpose"}
    assert "amount — должно быть больше 0" in body["detail"]
    assert "term_months — нужно целое число" in body["detail"]
    assert "purpose — допустимые значения: 'cash_gap'" in body["detail"]


async def test_broken_json(guest: AsyncClient):
    resp = await guest.post(
        "/assistant/chats", content="{broken", headers={"Content-Type": "application/json"}
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Проверьте данные: некорректный JSON"


async def test_builtin_errors_have_code_and_russian_detail(client: AsyncClient):
    resp = await client.get("/assistant/chats")  # без гостевой сессии
    assert resp.status_code == 401
    assert resp.json() == {
        "code": "guest_session_required",
        "detail": "Нужна гостевая сессия: получите токен в POST /assistant/guest-session",
    }
    assert resp.headers["www-authenticate"] == "Bearer"

    resp = await client.get("/api/no-such-path")
    assert resp.status_code == 404
    assert resp.json() == {"code": "path_not_found", "detail": "Адрес не найден"}

    resp = await client.delete("/api/credits/products")
    assert resp.status_code == 405
    assert resp.json()["code"] == "method_not_allowed"
    assert "GET" in resp.headers["allow"]


async def test_removed_applications_api_is_gone(client: AsyncClient):
    # Модуль заявок удалён: старые адреса не отвечают
    assert (await client.get("/api/applications")).status_code == 404
    assert (await client.post("/api/companies/build/applications", json={})).status_code == 404


async def test_datetimes_are_utc_with_z(guest: AsyncClient, companies: dict):
    # Без «Z» браузер прочитал бы время как местное и сдвинул на часовой пояс
    chat = (await guest.post("/assistant/chats", json={"company_id": "shop"})).json()
    url = f"/assistant/chats/{chat['id']}"
    await guest.post(f"{url}/messages", json={"content": "Нужно 2 млн"})
    history = (await guest.get(f"{url}/messages")).json()
    stored = (await guest.get(url)).json()

    timestamps = [companies["shop"]["created_at"], stored["created_at"], stored["updated_at"]]
    timestamps += [message["created_at"] for message in history]  # прочитаны обратно из БД
    assert all(value.endswith("Z") for value in timestamps), timestamps


async def test_frontend_routes_fall_back_to_index(tmp_path: Path):
    """Монолит отдаёт собранный фронтенд: адрес страницы SPA — index.html, ассеты — как есть."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<div id=app></div>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    site = FastAPI()
    site.mount("/", SpaStaticFiles(directory=tmp_path, html=True))

    async with AsyncClient(transport=ASGITransport(app=site), base_url="http://test") as browser:
        for page in ("/", "/cabinet/products", "/assistant"):
            resp = await browser.get(page)
            assert (resp.status_code, resp.text) == (200, "<div id=app></div>"), page
        assert (await browser.get("/assets/app.js")).text == "console.log(1)"
        assert (await browser.get("/assets/missing.js")).status_code == 404
