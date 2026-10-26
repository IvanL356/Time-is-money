"""Генератор синтетического мира с фиксированным seed.

Детерминизм: случайность — только из random.Random с явным зерном (строки хешируются SHA-512,
поэтому результат не зависит от PYTHONHASHSEED и машины). Один seed — один и тот же мир у
бэкенда и у мок-сервисов. Компании сценариев от seed не зависят вовсе (synthetic/specs.py).
"""

import random
from dataclasses import replace
from datetime import date

from app.modules.companies.domain.registry import inn_check_digits, ogrn_check_digit
from synthetic import reference as ref
from synthetic.documents import bank_statement, financial_statement
from synthetic.model import (
    Account,
    Behavior,
    Company,
    CreditHistory,
    FinanceMonth,
    Group,
    Loan,
    Membership,
    Person,
    RegistryRecord,
    RiskProfile,
    TaxRecord,
    World,
)
from synthetic.specs import SCENARIO_SPECS, SYNTHETIC_DOMAIN, TEST_ACCOUNTS, Spec, legacy_specs

DEFAULT_SEED = 20261020
DEFAULT_CLIENTS = 20
DEFAULT_PROSPECTS = 10
AS_OF = date(2026, 10, 1)  # данные «на дату»: последний месяц финансов — сентябрь 2026
WINDOW_MONTHS = 24

INDUSTRY_BY_OKVED = {industry.okved: industry for industry in ref.INDUSTRIES}

# Диапазоны параметров по профилю риска: (от, до)
PROFILE_RANGES: dict[RiskProfile, dict[str, tuple[float, float]]] = {
    RiskProfile.STRONG: {
        "trend": (0.004, 0.015),
        "margin": (0.10, 0.18),
        "volatility": (0.02, 0.05),
        "age_months": (48, 144),
        "debt_ratio": (0.02, 0.10),
        "past_overdue": (0, 0),
        "arrears": (0, 0),
        "inquiries": (0, 1),
    },
    RiskProfile.MODERATE: {
        "trend": (-0.003, 0.008),
        "margin": (0.06, 0.12),
        "volatility": (0.04, 0.08),
        "age_months": (24, 108),
        "debt_ratio": (0.08, 0.22),
        "past_overdue": (0, 10),
        "arrears": (0, 0),
        "inquiries": (0, 2),
    },
    RiskProfile.BORDERLINE: {
        "trend": (-0.015, -0.002),
        "margin": (0.01, 0.05),
        "volatility": (0.06, 0.10),
        "age_months": (14, 48),
        "debt_ratio": (0.20, 0.35),
        "past_overdue": (30, 59),
        "arrears": (20_000, 150_000),
        "inquiries": (1, 3),
    },
    RiskProfile.WEAK: {
        "trend": (-0.03, -0.01),
        "margin": (-0.06, 0.0),
        "volatility": (0.08, 0.12),
        "age_months": (12, 60),
        "debt_ratio": (0.30, 0.55),
        "past_overdue": (60, 89),
        "arrears": (100_000, 500_000),
        "inquiries": (2, 5),
    },
    RiskProfile.STOPPED: {
        "trend": (-0.04, -0.015),
        "margin": (-0.10, -0.02),
        "volatility": (0.10, 0.14),
        "age_months": (18, 96),
        "debt_ratio": (0.40, 0.70),
        "past_overdue": (90, 180),
        "arrears": (200_000, 1_500_000),
        "inquiries": (3, 7),
    },
}
# Доли профилей среди фоновых компаний
PROFILE_SHARES = {
    RiskProfile.STRONG: 0.30,
    RiskProfile.MODERATE: 0.30,
    RiskProfile.BORDERLINE: 0.20,
    RiskProfile.WEAK: 0.15,
    RiskProfile.STOPPED: 0.05,
}


def add_months(value: date, months: int) -> date:
    index = value.year * 12 + value.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month


def generate_world(
    seed: int = DEFAULT_SEED, clients: int = DEFAULT_CLIENTS, prospects: int = DEFAULT_PROSPECTS
) -> World:
    """Весь мир: компании сценариев, демо-компании, фоновые клиенты банка и «будущие клиенты»
    (есть только в реестрах), тестовые учётные записи и синтетические владельцы."""
    fixed = (*SCENARIO_SPECS, *legacy_specs())
    companies = [build_company(spec, random.Random(f"fixed:{spec.key}")) for spec in fixed]
    used_inns = {company.inn for company in companies}
    used_names = {company.name for company in companies}

    rng = random.Random(seed)
    accounts = list(TEST_ACCOUNTS)
    for number, spec in enumerate(_background_specs(rng, clients, prospects, used_inns, used_names), start=1):
        company = build_company(spec, random.Random(f"{seed}:{spec.key}"))
        if spec.group == Group.CLIENT:
            account = _owner_account(number, company)
            company = replace(company, owner_email=account.email)
            accounts.append(account)
        companies.append(company)
    return World(seed=seed, as_of=AS_OF, companies=tuple(companies), accounts=tuple(accounts))


# --- Фоновые компании -------------------------------------------------------------------


def _background_specs(
    rng: random.Random, clients: int, prospects: int, used_inns: set[str], used_names: set[str]
) -> list[Spec]:
    total = clients + prospects
    profiles = [profile for profile, share in PROFILE_SHARES.items() for _ in range(round(share * total))]
    profiles = (profiles + [RiskProfile.MODERATE] * total)[:total]
    rng.shuffle(profiles)

    specs = []
    for index, profile in enumerate(profiles):
        group = Group.CLIENT if index < clients else Group.PROSPECT
        industry = rng.choice(ref.INDUSTRIES)
        legal_form = "ip" if rng.random() < 0.4 else "ooo"
        head = _person(rng)
        inn, ogrn = _registry_numbers(rng, legal_form, used_inns)
        if legal_form == "ip":
            name = f"ИП {head.full_name}"
            founders = ()
        else:
            name = _company_name(rng, industry, used_names)
            founders = _founders(rng, head)
        used_names.add(name)
        registry_status = "active"
        if profile == RiskProfile.STOPPED and rng.random() < 0.5:
            registry_status = rng.choice(["liquidating", "bankruptcy"])
        specs.append(
            Spec(
                key=f"{group.value}-{index + 1:02d}",
                group=group,
                profile=profile,
                legal_form=legal_form,
                okved=industry.okved,
                name=name,
                head=head,
                founders=founders,
                inn=inn,
                ogrn=ogrn,
                registry_status=registry_status,
            )
        )
    # Будущие клиенты для негативных проверок: реестр отвечает дольше таймаута, «Прозрачный
    # бизнес» — не по контракту, компания в реестре ликвидируется (стоп-фактор)
    prospect_specs = [spec for spec in specs if spec.group == Group.PROSPECT]
    specials = [
        {"behaviors": {"registry": Behavior.TIMEOUT}},
        {"behaviors": {"transparent_business": Behavior.INVALID}},
        {"profile": RiskProfile.STOPPED, "registry_status": "liquidating"},
    ]
    for spec, changes in zip(reversed(prospect_specs), specials, strict=False):
        specs[specs.index(spec)] = replace(spec, **changes)
    return specs


def _person(rng: random.Random) -> Person:
    surname = rng.choice(ref.SURNAMES)
    if rng.random() < 0.5:
        return Person(f"{surname} {rng.choice(ref.MALE_FIRST)} {rng.choice(ref.MALE_PATRONYMIC)}", "male")
    female = ref.female_surname(surname)
    return Person(f"{female} {rng.choice(ref.FEMALE_FIRST)} {rng.choice(ref.FEMALE_PATRONYMIC)}", "female")


def _company_name(rng: random.Random, industry: ref.Industry, used: set[str]) -> str:
    while True:
        name = f"ООО «{rng.choice(ref.COMPANY_PREFIXES)} {rng.choice(industry.company_words)}»"
        if name not in used:
            return name


def _founders(rng: random.Random, head: Person) -> tuple[tuple[Person, int], ...]:
    if rng.random() < 0.6:
        return ((head, 100),)
    other = _person(rng)
    share = rng.choice([50, 60, 70, 80])
    return ((head, share), (other, 100 - share))


def _registry_numbers(rng: random.Random, legal_form: str, used: set[str]) -> tuple[str, str]:
    """Синтетические ИНН и ОГРН: код региона 00 — такого нет, номера не совпадут с настоящими.
    Инспекции 10–99 не пересекаются с заданными вручную компаниями (01–09)."""
    while True:
        inspection = f"{rng.randint(10, 99):02d}"
        year = f"{rng.randint(10, 24):02d}"
        if legal_form == "ooo":
            record = f"{rng.randint(0, 99_999):05d}"
            inn_body, ogrn_body = f"00{inspection}{record}", f"1{year}00{inspection}{record}"
        else:
            record = f"{rng.randint(0, 999_999):06d}"
            inn_body, ogrn_body = f"00{inspection}{record}", f"3{year}00{inspection}0{record}"
        inn = inn_body + inn_check_digits(inn_body)
        if inn not in used:
            used.add(inn)
            return inn, ogrn_body + ogrn_check_digit(ogrn_body)


def _owner_account(number: int, company: Company) -> Account:
    is_ip = company.legal_form == "ip"
    full_name = company.registry.head.full_name if is_ip else company.registry.founders[0][0]
    position = "Индивидуальный предприниматель" if is_ip else "Собственник"
    return Account(
        email=f"client{number:02d}@{SYNTHETIC_DOMAIN}",
        full_name=full_name,
        role="client",
        title=f"Синтетический собственник: {company.name}",
        memberships=(Membership(company.key, "owner", True, position),),
    )


# --- Одна компания ---------------------------------------------------------------------


def _uniform(rng: random.Random, bounds: tuple[float, float]) -> float:
    return rng.uniform(*bounds)


def build_company(spec: Spec, rng: random.Random) -> Company:
    industry = INDUSTRY_BY_OKVED[spec.okved]
    ranges = PROFILE_RANGES[spec.profile]
    employees = spec.employees or rng.randint(*industry.employees)
    if spec.legal_form == "ip" and not spec.employees:
        employees = min(employees, 15)  # ИП — как правило, микробизнес
    registration_date = spec.registration_date or add_months(
        AS_OF, -rng.randint(*(int(v) for v in ranges["age_months"]))
    ).replace(day=rng.randint(1, 28))

    finances = spec.finances or _finances(
        rng,
        industry,
        registration_date,
        start_revenue=spec.start_revenue or employees * rng.randint(*industry.revenue_per_employee),
        trend=spec.trend if spec.trend is not None else _uniform(rng, ranges["trend"]),
        margin=spec.margin if spec.margin is not None else _uniform(rng, ranges["margin"]),
        volatility=spec.volatility if spec.volatility is not None else _uniform(rng, ranges["volatility"]),
    )
    annual_revenue = _annual_revenue(finances)

    declared_debt = (
        spec.declared_debt
        if spec.declared_debt is not None
        else round(annual_revenue * _uniform(rng, ranges["debt_ratio"]), -4)
    )
    declared_payment = (
        spec.declared_payment
        if spec.declared_payment is not None
        else round(declared_debt / rng.randint(12, 36) * 1.12, -3)
    )
    # Слабые компании чаще занижают долги в анкете — бюро покажет больше
    understated = 1.0 if spec.profile in (RiskProfile.STRONG, RiskProfile.MODERATE) else rng.uniform(1.0, 1.3)
    bureau_debt = spec.bureau_debt if spec.bureau_debt is not None else round(declared_debt * understated, -4)
    bureau_payment = (
        spec.bureau_payment if spec.bureau_payment is not None else round(declared_payment * understated, -3)
    )

    head = spec.head or _person(rng)
    registry = _registry(rng, spec, industry, head, registration_date)
    tax = _tax(rng, spec, ranges, finances, employees, registration_date)
    past_overdue = (
        spec.past_overdue_days
        if spec.past_overdue_days is not None
        else rng.randint(*(int(v) for v in ranges["past_overdue"]))
    )
    current_days, current_amount = spec.current_overdue_days, spec.current_overdue_amount
    if spec.profile == RiskProfile.STOPPED and registry.status == "active" and not current_days:
        current_days = rng.randint(90, 180)  # стоп-фактор — текущая просрочка
        current_amount = round(bureau_debt * rng.uniform(0.1, 0.3), -3)
    credit_history = _credit_history(
        rng,
        spec,
        ranges,
        registration_date,
        bureau_debt,
        bureau_payment,
        past_overdue,
        current_days,
        current_amount,
    )

    inn = spec.inn or ""
    return Company(
        key=spec.key,
        group=spec.group,
        risk_profile=spec.profile,
        legal_form=spec.legal_form,
        name=spec.name or registry.short_name,
        activity=industry.activity,
        inn=inn,
        ogrn=spec.ogrn or "",
        registration_date=registration_date,
        okved=industry.okved,
        employees_count=employees,
        existing_debt=int(declared_debt),
        monthly_debt_payment=int(declared_payment),
        finances=finances,
        registry=registry,
        tax=tax,
        credit_history=credit_history,
        documents=(financial_statement(inn, registry, tax), bank_statement(inn, registry, finances)),
        owner_email=spec.owner_email,
        behaviors=dict(spec.behaviors),
        scenario=spec.scenario,
    )


def _finances(
    rng: random.Random,
    industry: ref.Industry,
    registration_date: date,
    *,
    start_revenue: int,
    trend: float,
    margin: float,
    volatility: float,
) -> tuple[FinanceMonth, ...]:
    """Помесячные выручка и прибыль за окно 24 месяца (или с месяца после регистрации)."""
    first = max(add_months(AS_OF, -WINDOW_MONTHS), add_months(registration_date.replace(day=1), 1))
    months = []
    for step in range(months_between(first, AS_OF)):
        month = add_months(first, step)
        level = start_revenue * (1 + trend) ** step * industry.seasonality[month.month - 1]
        revenue = max(round(level * (1 + rng.gauss(0, volatility)), -3), 0)
        profit = round(revenue * (margin + rng.gauss(0, volatility / 2)), -3)
        months.append(FinanceMonth(month, int(revenue), int(profit)))
    return tuple(months)


def _annual_revenue(finances: tuple[FinanceMonth, ...]) -> int:
    last = finances[-12:]
    return round(sum(month.revenue for month in last) / len(last) * 12) if last else 0


def _registry(
    rng: random.Random, spec: Spec, industry: ref.Industry, head: Person, registration_date: date
) -> RegistryRecord:
    region, city = rng.choice(ref.CITIES)
    street, house = rng.choice(ref.STREETS), rng.randint(1, 120)
    additional = tuple(
        sorted(other.okved for other in rng.sample(ref.INDUSTRIES, 3) if other.okved != industry.okved)[:2]
    )
    if spec.legal_form == "ip":
        surname, first, patronymic = head.full_name.split()
        return RegistryRecord(
            full_name=f"Индивидуальный предприниматель {head.full_name}",
            short_name=f"ИП {surname} {first[0]}. {patronymic[0]}.",
            status=spec.registry_status,
            okved_title=industry.okved_title,
            okved_additional=additional,
            region=region,
            city=city,
            address_line=f"ул. {street}, д. {house}",
            head=head,
            head_position="Индивидуальный предприниматель",
            founders=(),
            authorized_capital=None,
        )
    founders = spec.founders or _founders(rng, head)
    title = (spec.name or "").removeprefix("ООО ")
    return RegistryRecord(
        full_name=f"Общество с ограниченной ответственностью {title}",
        short_name=spec.name or "",
        status=spec.registry_status,
        okved_title=industry.okved_title,
        okved_additional=additional,
        region=region,
        city=city,
        address_line=f"ул. {street}, д. {house}, оф. {rng.randint(1, 40)}",
        head=head,
        head_position="Генеральный директор",
        founders=tuple((person.full_name, share) for person, share in founders),
        authorized_capital=rng.choice([10_000, 50_000, 100_000, 300_000, 500_000]),
    )


def _tax(
    rng: random.Random,
    spec: Spec,
    ranges: dict[str, tuple[float, float]],
    finances: tuple[FinanceMonth, ...],
    employees: int,
    registration_date: date,
) -> TaxRecord:
    year = AS_OF.year - 1
    # Данных за весь год может не быть (компания моложе или показатели за неполный период) —
    # тогда в пересчёте на год по тем месяцам, что есть
    in_year = [month for month in finances if month.month.year == year] or list(finances)
    scale = 12 / len(in_year) if in_year else 0
    revenue = round(sum(month.revenue for month in in_year) * scale, -3)
    profit = round(sum(month.profit for month in in_year) * scale, -3)

    if spec.legal_form == "ip":
        regime = rng.choices(["usn_income", "patent", "usn_income_expense"], [0.6, 0.2, 0.2])[0]
    elif revenue > 200_000_000:
        regime = "osno"
    else:
        regime = rng.choices(["usn_income_expense", "usn_income", "osno"], [0.6, 0.15, 0.25])[0]
    taxes = {
        "usn_income": revenue * 0.06,
        "patent": revenue * 0.03,
        "usn_income_expense": max(profit * 0.15, revenue * 0.01),
        "osno": max(profit, 0) * 0.20 + revenue * 0.04,
    }[regime]

    arrears = spec.tax_arrears
    if arrears is None:
        arrears = round(_uniform(rng, ranges["arrears"]), -3) if ranges["arrears"][1] else 0
    weak = spec.profile in (RiskProfile.WEAK, RiskProfile.STOPPED)
    stopped = spec.profile == RiskProfile.STOPPED
    size = "micro" if revenue <= 120_000_000 and employees <= 15 else "small"
    return TaxRecord(
        year=year,
        tax_regime=regime,
        sme_category="medium" if revenue > 800_000_000 else size,
        sme_since=max(add_months(registration_date.replace(day=1), 1), date(2016, 8, 1)).replace(day=10),
        average_headcount=employees,
        revenue=int(revenue),
        expenses=int(revenue - profit),
        taxes_paid=int(round(taxes, -3)),
        tax_arrears=int(arrears),
        penalties=int(round(arrears * 0.1, -2)),
        mass_address=weak and rng.random() < 0.3,
        mass_head=stopped and rng.random() < 0.2,
        unreliable_info=stopped and rng.random() < 0.3,
    )


def _credit_history(
    rng: random.Random,
    spec: Spec,
    ranges: dict[str, tuple[float, float]],
    registration_date: date,
    debt: int,
    payment: int,
    past_overdue: int,
    current_days: int,
    current_amount: int,
) -> CreditHistory:
    age = months_between(registration_date, AS_OF)
    loans: list[Loan] = []

    active = 0 if debt <= 0 else (1 if debt < 1_500_000 else rng.randint(1, 2))
    shares = [1.0] if active == 1 else ([s := rng.uniform(0.4, 0.7), 1 - s] if active == 2 else [])
    for number, share in enumerate(shares):
        loan_type = rng.choice(["loan", "credit_line", "leasing"])
        outstanding = int(round(debt * share, -3))
        opened = add_months(AS_OF, -rng.randint(3, max(3, min(30, age - 1))))
        overdue_here = number == 0 and current_days > 0
        loans.append(
            Loan(
                id=f"{spec.inn[-4:]}-a{number + 1}",
                type=loan_type,
                lender=rng.choice(ref.LENDERS[loan_type]),
                opened_at=opened,
                closed_at=None,
                amount=int(round(outstanding * rng.uniform(1.2, 2.0), -4)),
                outstanding=outstanding,
                monthly_payment=int(round(payment * share, -3)),
                max_overdue_days=current_days if overdue_here else 0,
                current_overdue_days=current_days if overdue_here else 0,
                current_overdue_amount=current_amount if overdue_here else 0,
            )
        )

    closed = 0 if age < 18 else rng.randint(0, 3)
    if past_overdue and age >= 12:
        closed = max(closed, 1)  # прошлая просрочка — по закрытому кредиту
    for number in range(closed):
        longest = min(24, age - 2)  # закрытый кредит целиком укладывается в жизнь компании
        if longest < 3:
            break
        loan_type = rng.choice(["loan", "overdraft", "card", "leasing"])
        lifetime = rng.randint(min(6, longest), longest)
        opened = add_months(AS_OF, -rng.randint(lifetime + 1, max(lifetime + 1, age - 1)))
        loans.append(
            Loan(
                id=f"{spec.inn[-4:]}-c{number + 1}",
                type=loan_type,
                lender=rng.choice(ref.LENDERS[loan_type]),
                opened_at=opened,
                closed_at=add_months(opened, lifetime),
                amount=int(round(rng.uniform(300_000, 5_000_000), -4)),
                outstanding=0,
                monthly_payment=0,
                max_overdue_days=past_overdue if number == 0 else 0,
                current_overdue_days=0,
                current_overdue_amount=0,
            )
        )
    inquiries = rng.randint(*(int(v) for v in ranges["inquiries"]))
    return CreditHistory(loans=tuple(sorted(loans, key=lambda loan: loan.opened_at)), inquiries_30d=inquiries)
