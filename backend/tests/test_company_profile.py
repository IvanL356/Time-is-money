"""Профиль компании по ИНН: данные из ЕГРЮЛ/ЕГРИП и ФНС вместо ручного ввода."""

from httpx import AsyncClient

from synthetic.config import world_from_settings
from synthetic.model import Group

WORLD = world_from_settings()
PROSPECTS = [c for c in WORLD.companies if c.group == Group.PROSPECT]
NORMAL = [c for c in PROSPECTS if not c.behaviors and c.registry.status == "active"]
SLOW = next(c for c in PROSPECTS if c.behaviors.get("registry"))
BROKEN_FNS = next(c for c in PROSPECTS if c.behaviors.get("transparent_business"))
LIQUIDATING = next(c for c in PROSPECTS if c.registry.status == "liquidating")
STRONG = next(c for c in WORLD.companies if c.key == "s1-severny-khleb")


async def test_lookup_fills_the_form(auth_client: AsyncClient):
    prospect = NORMAL[0]
    resp = await auth_client.get("/api/v1/companies/lookup", params={"inn": prospect.inn})
    assert resp.status_code == 200
    body = resp.json()
    assert (body["name"], body["legal_form"], body["ogrn"]) == (
        prospect.name,
        prospect.legal_form,
        prospect.ogrn,
    )
    assert body["registration_date"] == prospect.registration_date.isoformat()
    assert body["okved"] == prospect.okved and body["activity"]
    assert body["revenue_last_year"] == prospect.tax.revenue
    assert body["employees_count"] == prospect.employees_count
    assert body["already_in_bank"] is False
    assert body["business_age_months"] > 0


async def test_lookup_warns_and_explains(auth_client: AsyncClient):
    body = (await auth_client.get("/api/v1/companies/lookup", params={"inn": LIQUIDATING.inn})).json()
    assert body["is_active"] is False and "банк не сможет выдать кредит" in body["warnings"][0]

    body = (await auth_client.get("/api/v1/companies/lookup", params={"inn": BROKEN_FNS.inn})).json()
    assert body["revenue_last_year"] is None
    assert any("ФНС сейчас недоступны" in warning for warning in body["warnings"])

    body = (await auth_client.get("/api/v1/companies/lookup", params={"inn": STRONG.inn})).json()
    assert body["already_in_bank"] is True, "компания сценария уже клиент банка"


async def test_lookup_errors(auth_client: AsyncClient):
    resp = await auth_client.get("/api/v1/companies/lookup", params={"inn": "0001543219"})
    assert (resp.status_code, resp.json()["code"]) == (422, "invalid_inn")
    assert "контрольная цифра" in resp.json()["detail"]
    unknown = "0009999997"  # контрольные цифры верные, но такой компании в реестре нет
    resp = await auth_client.get("/api/v1/companies/lookup", params={"inn": unknown})
    assert (resp.status_code, resp.json()["code"]) == (422, "company_not_in_registry")
    resp = await auth_client.get("/api/v1/companies/lookup", params={"inn": SLOW.inn})
    assert (resp.status_code, resp.json()["code"]) == (503, "registry_unavailable")
    assert (await auth_client.get("/api/v1/companies/lookup", params={"inn": "123"})).status_code == 422


async def test_create_by_inn_only(auth_client: AsyncClient):
    prospect = NORMAL[1]
    resp = await auth_client.post("/api/v1/companies", json={"inn": prospect.inn})
    assert resp.status_code == 201
    company = resp.json()
    assert (company["name"], company["inn"], company["ogrn"], company["legal_form"]) == (
        prospect.name,
        prospect.inn,
        prospect.ogrn,
        prospect.legal_form,
    )
    assert company["declared_annual_revenue"] == prospect.tax.revenue
    assert company["employees_count"] == prospect.employees_count
    assert company["membership"]["role"] == "owner"

    # Подбор работает сразу: выручка — из ФНС, стаж — из реестра
    body = (
        await auth_client.post(
            f"/api/v1/companies/{company['id']}/recommendations",
            json={"amount": 1_000_000, "term_months": 12, "purpose": "working_capital"},
        )
    ).json()
    warnings = [warning for item in body["items"] for warning in item["warnings"]]
    assert "Выручка указана со слов клиента — банк сверит её с данными ФНС" in warnings


async def test_client_values_win_over_registry(auth_client: AsyncClient):
    prospect = NORMAL[2]
    body = (
        await auth_client.post(
            "/api/v1/companies", json={"inn": prospect.inn, "name": "Моё название", "employees_count": 3}
        )
    ).json()
    assert (body["name"], body["employees_count"], body["ogrn"]) == ("Моё название", 3, prospect.ogrn)


async def test_same_inn_twice_is_rejected(auth_client: AsyncClient, stranger: AsyncClient):
    resp = await stranger.post("/api/v1/companies", json={"inn": STRONG.inn})
    assert (resp.status_code, resp.json()["code"]) == (409, "company_inn_taken")


async def test_registry_down_allows_manual_entry(auth_client: AsyncClient, mocks_control: AsyncClient):
    prospect = NORMAL[3]
    await mocks_control.put("/_control/faults/registry", json={"error_rate": 1})
    resp = await auth_client.post("/api/v1/companies", json={"inn": prospect.inn})
    assert (resp.status_code, resp.json()["code"]) == (503, "registry_unavailable")

    manual = {"inn": prospect.inn, "name": "Заведено вручную", "activity": "Торговля"}
    resp = await auth_client.post("/api/v1/companies", json=manual)
    assert resp.status_code == 201
    assert (resp.json()["legal_form"], resp.json()["ogrn"]) == (prospect.legal_form, None)


async def test_inn_can_be_added_to_legacy_company(auth_client: AsyncClient):
    company = (
        await auth_client.post(
            "/api/v1/companies", json={"legal_form": "ooo", "name": "Без ИНН", "activity": "Услуги"}
        )
    ).json()
    url = f"/api/v1/companies/{company['id']}"
    prospect = NORMAL[4]
    resp = await auth_client.patch(url, json={"inn": prospect.inn, "declared_annual_revenue": 12_000_000})
    assert resp.status_code == 200
    body = resp.json()
    assert (body["inn"], body["ogrn"], body["legal_form"]) == (
        prospect.inn,
        prospect.ogrn,
        prospect.legal_form,
    )
    assert body["declared_annual_revenue"] == 12_000_000
    resp = await auth_client.patch(url, json={"inn": NORMAL[5].inn})
    assert (resp.status_code, resp.json()["code"]) == (409, "company_legal_form_locked")


async def test_manual_company_needs_basics(auth_client: AsyncClient):
    resp = await auth_client.post("/api/v1/companies", json={"name": "Только название"})
    assert resp.status_code == 422
    assert "без ИНН укажите" in resp.json()["detail"]
