"""Синтетический мир: детерминизм, корректность реквизитов, согласованность данных и сценариев."""

from collections import Counter

import pytest

from app.modules.catalog.domain.values import CreditProductData
from app.modules.catalog.infrastructure.seed_data import CREDIT_PRODUCTS
from app.modules.companies.domain.constants import LegalForm, business_size_by_revenue
from app.modules.companies.domain.registry import registry_problems
from app.modules.companies.domain.rules import estimate_annual_revenue
from app.modules.companies.domain.values import CompanyProfile, FinanceMonth
from app.modules.recommendations.domain.eligibility import check_eligibility
from app.modules.recommendations.domain.values import LoanRequest
from synthetic.docs import DOC, current_block, generated_block
from synthetic.generator import (
    AS_OF,
    DEFAULT_CLIENTS,
    DEFAULT_PROSPECTS,
    DEFAULT_SEED,
    add_months,
    generate_world,
)
from synthetic.model import Behavior, Group, RiskProfile
from synthetic.specs import OWNER_EMAIL, SCENARIO_KEYS

WORLD = generate_world()
# Каталог как его отдаёт БД: у необязательных полей — значения по умолчанию из модели
PRODUCT_DEFAULTS = {"id": "00000000-0000-0000-0000-000000000000", "requires_collateral": False}
PRODUCTS = {
    data["slug"]: CreditProductData.model_validate(PRODUCT_DEFAULTS | data) for data in CREDIT_PRODUCTS
}


def test_same_seed_same_world_and_scenarios_do_not_depend_on_seed():
    assert generate_world() == WORLD
    other = generate_world(seed=7)
    assert other != WORLD
    fixed = {Group.SCENARIO, Group.LEGACY}
    assert [c for c in other.companies if c.group in fixed] == [
        c for c in WORLD.companies if c.group in fixed
    ]


def test_composition():
    groups = Counter(company.group for company in WORLD.companies)
    assert groups == {
        Group.SCENARIO: 6,
        Group.LEGACY: 3,
        Group.CLIENT: DEFAULT_CLIENTS,
        Group.PROSPECT: DEFAULT_PROSPECTS,
    }
    background = {c.risk_profile for c in WORLD.companies if c.group in (Group.CLIENT, Group.PROSPECT)}
    assert background == set(RiskProfile), "в фоне есть компании всех профилей риска"
    assert {c.legal_form for c in WORLD.companies} == {"ip", "ooo"}


def test_registry_numbers_are_valid_unique_and_synthetic():
    inns = [company.inn for company in WORLD.companies]
    assert len(set(inns)) == len(inns)
    assert len({company.name for company in WORLD.companies}) == len(inns)
    for company in WORLD.companies:
        assert registry_problems(LegalForm(company.legal_form), company.inn, company.ogrn) == [], company.name
        assert company.inn.startswith("00"), "код региона 00 — не совпадёт с настоящим налогоплательщиком"


def test_finances_are_consistent():
    for company in WORLD.companies:
        months = [month.month for month in company.finances]
        assert months == [add_months(months[0], step) for step in range(len(months))], company.name
        assert months[-1] == add_months(AS_OF, -1)
        assert all(month.revenue >= 0 for month in company.finances)
        if company.group != Group.LEGACY:
            assert months[0] > company.registration_date, "показатели — только после регистрации"


def test_bureau_and_registry_follow_risk_profile():
    for company in WORLD.companies:
        loans = company.credit_history.loans
        worst = max((loan.max_overdue_days for loan in loans), default=0)
        current = max((loan.current_overdue_days for loan in loans), default=0)
        if company.risk_profile == RiskProfile.STRONG:
            assert worst == current == 0 and company.tax.tax_arrears == 0, company.name
        if company.risk_profile == RiskProfile.STOPPED:
            assert current >= 90 or company.registry.status != "active", company.name
        for loan in loans:
            assert loan.opened_at >= company.registration_date.replace(day=1), company.name
            assert loan.is_active == (loan.outstanding > 0 or loan.closed_at is None)


def test_documents_are_marked_synthetic():
    for company in WORLD.companies:
        assert {document.kind for document in company.documents} == {"financial_statement", "bank_statement"}
        for document in company.documents:
            assert company.inn in document.content and "СИНТЕТИЧЕСКИЕ" in document.content


# --- Сценарии -----------------------------------------------------------------------------


def profile(company) -> CompanyProfile:
    finances = [
        FinanceMonth(month=m.month, revenue=m.revenue, profit=m.profit, pmkm=None) for m in company.finances
    ]
    annual = estimate_annual_revenue(finances[-12:])
    return CompanyProfile(
        id="00000000-0000-0000-0000-000000000000",
        name=company.name,
        legal_form=company.legal_form,
        activity=company.activity,
        annual_revenue=annual,
        business_size=business_size_by_revenue(annual),
        finances=finances[-6:],
        recommended_strategy=None,
    )


SCENARIOS = sorted((c for c in WORLD.companies if c.scenario), key=lambda c: c.scenario.number)


def test_six_scenarios_belong_to_test_owner():
    assert [company.scenario.number for company in SCENARIOS] == [1, 2, 3, 4, 5, 6]
    assert {company.owner_email for company in SCENARIOS} == {OWNER_EMAIL}


@pytest.mark.parametrize("company", SCENARIOS, ids=lambda company: company.key)
def test_scenario_request_fits_product(company):
    """Заявка сценария проходит жёсткие требования продукта — результат решают скоринг и политика."""
    request = company.scenario.request
    loan = LoanRequest(
        amount=request.amount,
        term_months=request.term_months,
        purpose=request.purpose,
        has_collateral=request.has_collateral,
    )
    assert check_eligibility(PRODUCTS[request.product_slug], profile(company), loan) == []


def test_scenario_data_supports_expected_outcome():
    by_number = {company.scenario.number: company for company in SCENARIOS}
    annual = {number: profile(company).annual_revenue for number, company in by_number.items()}

    def bureau(company):
        loans = company.credit_history.loans
        return (
            sum(loan.outstanding for loan in loans if loan.is_active),
            max((loan.max_overdue_days for loan in loans), default=0),
            max((loan.current_overdue_days for loan in loans), default=0),
        )

    assert bureau(by_number[1])[1:] == (0, 0)  # 1: чистая история
    assert by_number[2].scenario.request.amount > annual[2] / 3  # 2: сумма больше трети выручки
    assert by_number[3].scenario.request.has_collateral  # 3: залог заявлен, но не описан
    debt, worst, _ = bureau(by_number[4])
    assert debt > by_number[4].existing_debt and 30 <= worst < 60  # 4: долг больше заявленного
    assert bureau(by_number[5])[2] >= 90 and by_number[5].tax.tax_arrears > 0  # 5: стоп-факторы
    assert by_number[6].behaviors == {"credit_bureau": Behavior.UNAVAILABLE}  # 6: бюро недоступно


# --- Учётные записи -----------------------------------------------------------------------


def test_accounts():
    accounts = {account.email: account for account in WORLD.accounts}
    assert len(accounts) == len(WORLD.accounts)
    test_roles = Counter(account.role for account in WORLD.accounts if account.is_test_account)
    assert test_roles == {"client": 3, "manager": 2, "analyst": 1}
    keys = {company.key for company in WORLD.companies}
    for account in WORLD.accounts:
        assert account.email.endswith(".test"), "домен .test зарезервирован — писем никто не получит"
        assert all(membership.company_key in keys for membership in account.memberships)
    owner = accounts[OWNER_EMAIL]
    assert [m.company_key for m in owner.memberships] == list(SCENARIO_KEYS)
    clients = [company for company in WORLD.companies if company.group == Group.CLIENT]
    assert all(company.owner_email in accounts for company in clients)
    assert all(company.owner_email is None for company in WORLD.companies if company.group == Group.PROSPECT)


def test_test_data_doc_matches_generator():
    block = current_block(DOC.read_text(encoding="utf-8"))
    expected = generated_block(generate_world(DEFAULT_SEED, DEFAULT_CLIENTS, DEFAULT_PROSPECTS))
    assert block == expected, "обновите документацию: python -m synthetic docs --write"
