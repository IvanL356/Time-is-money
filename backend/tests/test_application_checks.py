"""Проверки заявки: форма до отправки и полнота со стороны банка — чистые правила."""

import uuid

from app.modules.applications.domain.checks import Draft, bank_issues, form_issues
from app.modules.catalog.domain.values import CreditProductData
from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.companies.domain.constants import BusinessSize, LegalForm
from app.modules.companies.domain.values import CompanyProfile
from app.modules.documents.domain.constants import DocumentKind

DEFAULTS = {"id": uuid.uuid4(), "requires_collateral": False}
PRODUCTS = {data["slug"]: CreditProductData.model_validate(DEFAULTS | data) for data in CREDIT_PRODUCTS}


def company(**overrides) -> CompanyProfile:
    data = {
        "id": uuid.uuid4(),
        "name": "ООО «Проверка»",
        "legal_form": LegalForm.OOO,
        "activity": "Торговля",
        "annual_revenue": 90_000_000,
        "business_size": BusinessSize.SMALL,
        "finances": [],
        "recommended_strategy": None,
        "inn": "0001543218",
        "business_age_months": 60,
    }
    return CompanyProfile.model_validate(data | overrides)


def codes(issues) -> list[str]:
    return [issue.code for issue in issues]


GOOD = Draft("working-capital", 5_000_000, 24, "working_capital")


def test_complete_form_has_no_issues():
    assert form_issues(GOOD, PRODUCTS["working-capital"], company()) == []


def test_empty_draft_lists_everything():
    assert codes(form_issues(Draft(), None, company(inn=None))) == [
        "product_required",
        "amount_required",
        "term_required",
        "purpose_required",
        "company_inn_required",
    ]


def test_product_requirements_are_explained():
    product = PRODUCTS["investment"]
    draft = Draft("investment", 1_000_000, 6, "cash_gap")
    issues = form_issues(
        draft, product, company(legal_form=LegalForm.IP, annual_revenue=10_000_000, business_age_months=6)
    )
    assert codes(issues) == [
        "amount_out_of_range",
        "term_out_of_range",
        "purpose_not_supported",
        "legal_form_not_supported",
        "collateral_required",
        "revenue_below_minimum",
        "business_too_young",
    ]
    by_code = {issue.code: issue for issue in issues}
    assert by_code["amount_out_of_range"].field == "amount"
    assert "от 5 000 000 ₽ до 500 000 000 ₽" in by_code["amount_out_of_range"].message
    assert "«кассовый разрыв»" in by_code["purpose_not_supported"].message
    assert "недоступен для ИП" in by_code["legal_form_not_supported"].message


def test_other_purpose_needs_details():
    draft = Draft("express-loan", 1_000_000, 12, "other")
    assert codes(form_issues(draft, PRODUCTS["express-loan"], company())) == ["purpose_details_required"]


def test_bank_asks_for_collateral_details_and_statements():
    product = PRODUCTS["investment"]
    draft = Draft("investment", 15_000_000, 48, "equipment", has_collateral=True)
    assert codes(bank_issues(draft, product, company(), set())) == [
        "collateral_details",
        "financial_statement",
    ]

    described = Draft(
        "investment",
        15_000_000,
        48,
        "equipment",
        has_collateral=True,
        details={"collateral": {"description": "Склад 600 м²", "value": 30_000_000}},
    )
    assert bank_issues(described, product, company(), {DocumentKind.FINANCIAL_STATEMENT}) == []


def test_statements_depend_on_amount():
    product = PRODUCTS["working-capital"]
    assert bank_issues(GOOD, product, company(), set()) == []
    big = Draft("working-capital", 10_000_000, 24, "working_capital")
    assert codes(bank_issues(big, product, company(), set())) == ["financial_statement"]


def test_unknown_revenue_is_requested():
    issues = bank_issues(GOOD, PRODUCTS["working-capital"], company(revenue_source="none"), set())
    assert codes(issues) == ["annual_revenue"]
