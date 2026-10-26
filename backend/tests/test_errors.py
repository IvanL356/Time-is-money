from httpx import AsyncClient


async def test_validation_errors_are_readable(demo_client: AsyncClient, companies: dict):
    # Незаполненная форма подбора: сумма 0, пустой срок, цель не выбрана
    company = companies["ООО «СтройДом»"]
    draft = {"amount": 0, "term_months": "", "purpose": ""}
    resp = await demo_client.post(f"/api/v1/companies/{company['id']}/recommendations", json=draft)

    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "validation_error"
    assert {error["field"] for error in body["errors"]} == {"amount", "term_months", "purpose"}
    assert "amount — должно быть больше 0" in body["detail"]
    assert "term_months — нужно целое число" in body["detail"]
    assert "purpose — допустимые значения: 'cash_gap'" in body["detail"]


async def test_broken_json_and_bad_email(client: AsyncClient):
    resp = await client.post(
        "/api/v1/auth/register", content="{broken", headers={"Content-Type": "application/json"}
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Проверьте данные: некорректный JSON"

    resp = await client.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": "secret123", "full_name": "Анна"}
    )
    assert resp.json()["errors"] == [{"field": "email", "message": "некорректный email"}]


async def test_builtin_errors_have_code_and_russian_detail(client: AsyncClient):
    resp = await client.get("/api/v1/companies")  # без токена
    assert resp.status_code == 401
    assert resp.json() == {"code": "not_authenticated", "detail": "Требуется авторизация"}
    assert resp.headers["www-authenticate"] == "Bearer"

    resp = await client.get("/api/v1/no-such-path")
    assert resp.status_code == 404
    assert resp.json() == {"code": "path_not_found", "detail": "Адрес не найден"}

    resp = await client.delete("/api/v1/credits/products")
    assert resp.status_code == 405
    assert resp.json()["code"] == "method_not_allowed"
    assert "GET" in resp.headers["allow"]


async def test_no_global_applications_list(demo_client: AsyncClient):
    # Заявки — внутри компании (/companies/{id}/applications); общего списка всех заявок нет
    resp = await demo_client.get("/api/v1/applications")
    assert (resp.status_code, resp.json()["code"]) == (404, "path_not_found")
