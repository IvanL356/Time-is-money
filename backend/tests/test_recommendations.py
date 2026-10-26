from httpx import AsyncClient


async def test_recommendations_for_own_company(demo_client: AsyncClient, companies: dict):
    company = companies["ООО «СтройДом»"]
    resp = await demo_client.post(
        f"/api/v1/companies/{company['id']}/recommendations",
        json={"amount": 3_000_000, "term_months": 24, "purpose": "working_capital"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["scorer"] == "rule_based_v1"
    assert body["request"]["has_collateral"] is False
    assert body["items"], "должен найтись хотя бы один продукт"
    scores = [item["score"] for item in body["items"]]
    assert scores == sorted(scores, reverse=True)
    # Причины — факторы предварительной оценки риска по профилю, те же, что в решении по заявке
    assert "Выручка быстро растёт (17,1 %)" in body["items"][0]["reasons"]
    assert body["items"][0]["approval_probability"] >= 0.75, "сильная компания, сумма по силам"
    rejected = {r["name"]: r["reasons"] for r in body["rejected"]}
    assert "Требуется залог" in rejected["Инвестиционный кредит"]


async def test_revenue_requirement_uses_monthly_finances(demo_client: AsyncClient, companies: dict):
    # У кофейни ≈ 1,2 млн выручки в месяц — около 15 млн в год: до 60 млн инвестиционного кредита далеко
    company = companies["Кофейня «Зерно»"]
    body = (
        await demo_client.post(
            f"/api/v1/companies/{company['id']}/recommendations",
            json={"amount": 6_000_000, "term_months": 36, "purpose": "expansion", "has_collateral": True},
        )
    ).json()
    rejected = {r["name"]: r["reasons"] for r in body["rejected"]}
    assert "Нужна годовая выручка от 60 000 000 ₽" in rejected["Инвестиционный кредит"]
    assert "Недоступен для ИП" in rejected["Инвестиционный кредит"]
    assert body["items"], "экспресс-кредит и госпрограмма кофейне подходят"


async def test_collateral_unlocks_secured_products(demo_client: AsyncClient, companies: dict):
    company = companies["ООО «СтройДом»"]
    loan = {"amount": 10_000_000, "term_months": 60, "purpose": "real_estate"}
    url = f"/api/v1/companies/{company['id']}/recommendations"

    without = {item["product"]["slug"] for item in (await demo_client.post(url, json=loan)).json()["items"]}
    with_collateral = (await demo_client.post(url, json=loan | {"has_collateral": True})).json()
    assert "investment" not in without
    assert "investment" in {item["product"]["slug"] for item in with_collateral["items"]}


def _profile(**overrides):
    import uuid

    from app.modules.companies.domain.constants import BusinessSize, LegalForm
    from app.modules.companies.domain.values import CompanyProfile

    data = {
        "id": uuid.uuid4(),
        "name": "ООО «Проверка»",
        "legal_form": LegalForm.OOO,
        "activity": "Торговля",
        "annual_revenue": 20_000_000,
        "business_size": BusinessSize.MICRO,
        "finances": [],
        "recommended_strategy": None,
        "business_age_months": 30,
    }
    return CompanyProfile.model_validate(data | overrides)


def _product(slug: str):
    import uuid

    from app.modules.catalog.domain.values import CreditProductData
    from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS

    data = next(item for item in CREDIT_PRODUCTS if item["slug"] == slug)
    return CreditProductData.model_validate({"id": uuid.uuid4(), "requires_collateral": False} | data)


def test_business_age_is_checked_and_explained():
    from app.modules.recommendations.domain.eligibility import check_eligibility, explain_fit
    from app.modules.recommendations.domain.values import LoanRequest

    loan = LoanRequest(amount=1_000_000, term_months=12, purpose="working_capital")
    product = _product("express-loan")
    assert check_eligibility(product, _profile(business_age_months=6), loan) == [
        "Нужен стаж бизнеса от 12 мес. — у компании 6 мес."
    ]
    reasons, warnings = explain_fit(product, _profile(), loan)
    assert reasons == [
        "Подходит для цели «пополнение оборотных средств»",
        "Сумма и срок в пределах продукта: до 10 000 000 ₽ на срок до 36 мес.",
        "Выручка 20 000 000 ₽ в год — выше требования 6 000 000 ₽",
        "Стаж 30 мес. — требование от 12 мес.",
    ]
    assert warnings == []
    _, warnings = explain_fit(product, _profile(business_age_months=None, revenue_source="declared"), loan)
    assert warnings == [
        "Выручка указана со слов клиента — банк сверит её с данными ФНС",
        "Стаж бизнеса неизвестен — банк проверит его по ЕГРЮЛ/ЕГРИП",
    ]


async def test_amount_above_policy_limit_lowers_chance(demo_client: AsyncClient, companies: dict):
    # Кофейня: ≈ 15 млн выручки в год — 9 млн за год бизнесу не обслужить
    company = companies["Кофейня «Зерно»"]
    url = f"/api/v1/companies/{company['id']}/recommendations"
    small = (
        await demo_client.post(
            url, json={"amount": 1_000_000, "term_months": 24, "purpose": "working_capital"}
        )
    ).json()
    large = (
        await demo_client.post(
            url, json={"amount": 9_000_000, "term_months": 12, "purpose": "working_capital"}
        )
    ).json()
    chance = {item["product"]["slug"]: item["approval_probability"] for item in small["items"]}
    item = next(item for item in large["items"] if item["product"]["slug"] in chance)
    assert item["approval_probability"] < chance[item["product"]["slug"]]
    assert item["warnings"][0].startswith("Сумма выше, чем бизнес может обслуживать")
