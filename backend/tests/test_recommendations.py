import uuid

from httpx import AsyncClient

from app.modules.catalog.domain.constants import CreditPurpose, ProductType
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.domain.constants import LegalForm
from app.modules.recommendations.domain.eligibility import check_eligibility
from app.modules.recommendations.domain.values import Borrower, LoanRequest


async def test_recommendations_for_company(client: AsyncClient):
    resp = await client.post(
        "/api/companies/cafe/recommendations",
        json={"amount": 1_500_000, "term_months": 24, "purpose": "working_capital"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["scorer"] == "rule_based_v0"
    assert body["request"]["has_collateral"] is False
    assert body["items"], "должен найтись хотя бы один продукт"
    scores = [item["score"] for item in body["items"]]
    assert scores == sorted(scores, reverse=True)
    # Причины из показателей компании: прибыль растёт каждый месяц, бизнесу больше трёх лет
    assert "Прибыль стабильно растёт месяц к месяцу" in body["items"][0]["reasons"]
    assert "Бизнес работает больше трёх лет" in body["items"][0]["reasons"]
    rejected = {r["name"]: r["reasons"] for r in body["rejected"]}
    assert "Продукт не подходит под эту цель кредита" in rejected["Кредит на оборудование"]


async def test_unknown_company(client: AsyncClient):
    resp = await client.post(
        "/api/companies/bakery/recommendations",
        json={"amount": 1_000_000, "term_months": 12, "purpose": "working_capital"},
    )
    assert (resp.status_code, resp.json()["code"]) == (404, "company_not_found")


async def test_collateral_unlocks_secured_products(client: AsyncClient):
    loan = {"amount": 10_000_000, "term_months": 60, "purpose": "real_estate"}
    url = "/api/companies/build/recommendations"

    without = (await client.post(url, json=loan)).json()
    assert "invest" not in {item["product"]["slug"] for item in without["items"]}
    assert (
        "Требуется залог" in {r["name"]: r["reasons"] for r in without["rejected"]}["Инвестиционный кредит"]
    )
    with_collateral = (await client.post(url, json=loan | {"has_collateral": True})).json()
    assert "invest" in {item["product"]["slug"] for item in with_collateral["items"]}


def product(**overrides) -> CreditProductData:
    data = {
        "id": uuid.uuid4(),
        "slug": "check",
        "name": "Проверочный",
        "product_type": ProductType.WORKING_CAPITAL,
        "description": "",
        "min_amount": 100_000,
        "max_amount": 10_000_000,
        "min_term_months": 3,
        "max_term_months": 36,
        "rate_from": 15.0,
        "rate_to": 20.0,
        "requires_collateral": False,
        "min_business_age_months": 12,
        "min_annual_revenue": 6_000_000,
        "legal_forms": [LegalForm.OOO],
        "purposes": [CreditPurpose.WORKING_CAPITAL],
        "decision_days": 1,
    }
    return CreditProductData(**data | overrides)


LOAN = LoanRequest(amount=1_000_000, term_months=12, purpose=CreditPurpose.WORKING_CAPITAL)


def test_known_facts_are_hard_requirements():
    borrower = Borrower(legal_form=LegalForm.IP, annual_revenue=3_000_000, business_age_months=6)
    problems, unchecked = check_eligibility(product(), borrower, LOAN)
    assert problems == [
        "Недоступен для ИП",
        "Нужна годовая выручка от 6 000 000 ₽",
        "Бизнес должен работать от 12 мес.",
    ]
    assert unchecked == []


def test_unknown_facts_are_warnings_not_rejections():
    # Гость без компании ничего не рассказал о бизнесе — продукт не отбрасываем, а предупреждаем
    problems, unchecked = check_eligibility(product(), Borrower(), LOAN)
    assert problems == []
    assert unchecked == [
        "Форма бизнеса не указана — доступность для ИП/ООО не проверена",
        "Выручка неизвестна, а нужна от 6 000 000 ₽ в год",
        "Стаж бизнеса неизвестен, а нужен от 12 мес.",
    ]
