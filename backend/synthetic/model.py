"""Сущности синтетического мира. Неизменяемые: мир строится один раз по seed и только читается."""

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any


class Group(StrEnum):
    """Откуда компания в мире и что с ней делает бэкенд."""

    SCENARIO = "scenario"  # клиент банка под сквозной сценарий проверки (тестовый собственник)
    LEGACY = "legacy"  # демо-компании прошлой версии кабинета (демо-пользователь)
    CLIENT = "client"  # клиент банка со своим синтетическим владельцем — фон и объём данных
    PROSPECT = "prospect"  # есть в реестрах, но ещё не клиент: её можно завести в кабинете самому


class RiskProfile(StrEnum):
    STRONG = "strong"  # растущая выручка, прибыль, чистая кредитная история
    MODERATE = "moderate"
    BORDERLINE = "borderline"  # падающая прибыль, прошлая просрочка 30–59 дней, небольшой налоговый долг
    WEAK = "weak"  # убытки, просрочка 60–89 дней, высокая нагрузка
    STOPPED = "stopped"  # стоп-фактор: просрочка 90+ дней или компания ликвидируется


class Behavior(StrEnum):
    """Как мок отвечает по этой компании независимо от общей доли сбоев."""

    UNAVAILABLE = "unavailable"  # всегда 503
    TIMEOUT = "timeout"  # отвечает дольше таймаута клиента
    INVALID = "invalid"  # 200, но ответ не по контракту


@dataclass(frozen=True)
class Person:
    full_name: str
    gender: str  # male / female


@dataclass(frozen=True)
class FinanceMonth:
    month: date  # первое число месяца
    revenue: int
    profit: int


@dataclass(frozen=True)
class RegistryRecord:
    """Сведения ЕГРЮЛ (ООО) или ЕГРИП (ИП)."""

    full_name: str
    short_name: str
    status: str  # active, liquidating, liquidated, bankruptcy
    okved_title: str
    okved_additional: tuple[str, ...]
    region: str
    city: str
    address_line: str
    head: Person
    head_position: str
    founders: tuple[tuple[str, int], ...]  # (ФИО, доля %); у ИП — пусто
    authorized_capital: int | None  # у ИП — нет


@dataclass(frozen=True)
class TaxRecord:
    """Сведения сервиса ФНС «Прозрачный бизнес» за последний полный год."""

    year: int
    tax_regime: str  # usn_income, usn_income_expense, osno, patent
    sme_category: str  # micro, small, medium
    sme_since: date
    average_headcount: int
    revenue: int
    expenses: int
    taxes_paid: int
    tax_arrears: int
    penalties: int
    mass_address: bool
    mass_head: bool
    unreliable_info: bool


@dataclass(frozen=True)
class Loan:
    id: str
    type: str  # loan, credit_line, overdraft, leasing, card
    lender: str
    opened_at: date
    closed_at: date | None
    amount: int
    outstanding: int
    monthly_payment: int
    max_overdue_days: int  # худшая просрочка за всё время
    current_overdue_days: int
    current_overdue_amount: int

    @property
    def is_active(self) -> bool:
        return self.closed_at is None


@dataclass(frozen=True)
class CreditHistory:
    loans: tuple[Loan, ...]
    inquiries_30d: int  # запросов истории за 30 дней: много — признак поиска денег везде


@dataclass(frozen=True)
class Document:
    kind: str  # financial_statement, bank_statement
    title: str
    file_name: str
    content: str


@dataclass(frozen=True)
class ScenarioRequest:
    """С какими параметрами подать заявку, чтобы пройти сценарий."""

    product_slug: str
    amount: int
    term_months: int
    purpose: str
    has_collateral: bool = False


@dataclass(frozen=True)
class Scenario:
    number: int
    title: str
    expected: str  # чем должен закончиться сценарий
    request: ScenarioRequest


@dataclass(frozen=True)
class Company:
    key: str  # стабильный идентификатор внутри мира
    group: Group
    risk_profile: RiskProfile
    legal_form: str  # ip / ooo
    name: str
    activity: str
    inn: str
    ogrn: str
    registration_date: date
    okved: str
    employees_count: int
    existing_debt: int  # со слов клиента
    monthly_debt_payment: int
    finances: tuple[FinanceMonth, ...]
    registry: RegistryRecord
    tax: TaxRecord
    credit_history: CreditHistory
    documents: tuple[Document, ...]
    owner_email: str | None  # кто собственник в кабинете; у PROSPECT — никто
    behaviors: dict[str, Behavior] = field(default_factory=dict)  # источник → поведение мока
    scenario: Scenario | None = None


@dataclass(frozen=True)
class Membership:
    company_key: str
    role: str  # owner, accountant, employee
    can_submit: bool
    position: str | None = None


@dataclass(frozen=True)
class Account:
    """Учётная запись для входа: тестовые роли и синтетические владельцы компаний."""

    email: str
    full_name: str
    role: str  # client, manager, analyst
    title: str  # кто это и что может — для документации
    memberships: tuple[Membership, ...] = ()
    is_test_account: bool = False  # для проверки жюри — в таблице docs/TEST_DATA.md


@dataclass(frozen=True)
class World:
    seed: int
    as_of: date  # на какую дату данные: последний месяц финансов — предыдущий
    companies: tuple[Company, ...]
    accounts: tuple[Account, ...]

    def company(self, key: str) -> Company:
        return next(company for company in self.companies if company.key == key)

    def by_inn(self) -> dict[str, Company]:
        return {company.inn: company for company in self.companies}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
