"""Заданные вручную части мира: компании под сквозные сценарии и тестовые учётные записи.

Компании сценариев не зависят от seed: их реквизиты и параметры фиксированы, поэтому сценарии
проверки и документация не меняются, если сгенерировать фон с другим seed.
"""

from dataclasses import dataclass, field
from datetime import date

from app.modules.companies.domain.registry import inn_check_digits, ogrn_check_digit
from app.modules.companies.infrastructure.seed_data import DEMO_COMPANIES
from synthetic.model import (
    Account,
    Behavior,
    FinanceMonth,
    Group,
    Membership,
    Person,
    RiskProfile,
    Scenario,
    ScenarioRequest,
)

TEST_DOMAIN = "demo.alfa-credit.test"  # .test зарезервирован (RFC 2606): такой почты не существует
SYNTHETIC_DOMAIN = "synthetic.alfa-credit.test"

OWNER_EMAIL = f"owner@{TEST_DOMAIN}"
OWNER = Person("Соколова Анна Викторовна", "female")


@dataclass(frozen=True)
class Spec:
    """Рецепт компании. Пустые поля генератор заполняет по профилю риска."""

    key: str
    group: Group
    profile: RiskProfile
    legal_form: str
    okved: str
    name: str | None = None
    head: Person | None = None  # руководитель ООО или сам ИП
    founders: tuple[tuple[Person, int], ...] | None = None
    inn: str | None = None
    ogrn: str | None = None
    registration_date: date | None = None
    employees: int | None = None
    start_revenue: int | None = None  # выручка в первый месяц окна, ₽
    trend: float | None = None  # рост выручки за месяц
    margin: float | None = None
    volatility: float | None = None
    finances: tuple[FinanceMonth, ...] | None = None  # заданы явно — генератор их не строит
    declared_debt: int | None = None  # долг со слов клиента
    declared_payment: int | None = None
    bureau_debt: int | None = None  # фактический долг по БКИ; пусто — как заявлено
    bureau_payment: int | None = None
    past_overdue_days: int | None = None  # худшая просрочка в прошлом (по закрытому кредиту)
    current_overdue_days: int = 0
    current_overdue_amount: int = 0
    tax_arrears: int | None = None
    registry_status: str = "active"
    owner_email: str | None = None
    behaviors: dict[str, Behavior] = field(default_factory=dict)
    scenario: Scenario | None = None


def _inn(body: str) -> str:
    return body + inn_check_digits(body)


def _ogrn(body: str) -> str:
    return body + ogrn_check_digit(body)


def _founder(*shares: tuple[Person, int]) -> tuple[tuple[Person, int], ...]:
    return shares


SCENARIO_SPECS: tuple[Spec, ...] = (
    Spec(
        key="s1-severny-khleb",
        group=Group.SCENARIO,
        profile=RiskProfile.STRONG,
        legal_form="ooo",
        okved="10.71",
        name="ООО «Северный Хлеб»",
        head=Person("Беляев Роман Олегович", "male"),
        founders=_founder((OWNER, 100)),
        inn=_inn("000301071"),
        ogrn=_ogrn("119000301071"),
        registration_date=date(2019, 4, 11),
        employees=34,
        start_revenue=4_600_000,
        trend=0.008,
        margin=0.12,
        volatility=0.03,
        declared_debt=2_400_000,
        declared_payment=150_000,
        past_overdue_days=0,
        tax_arrears=0,
        owner_email=OWNER_EMAIL,
        scenario=Scenario(
            1,
            "Мгновенное предодобрение",
            "Сильная компания, сумма в пределах лимита: предодобрение на запрошенных условиях",
            ScenarioRequest("working-capital", 5_000_000, 24, "working_capital"),
        ),
    ),
    Spec(
        key="s2-motor-servis",
        group=Group.SCENARIO,
        profile=RiskProfile.MODERATE,
        legal_form="ooo",
        okved="45.20",
        name="ООО «Мотор Сервис»",
        head=Person("Ковалёв Игорь Петрович", "male"),
        founders=_founder((OWNER, 70), (Person("Ковалёв Игорь Петрович", "male"), 30)),
        inn=_inn("000304520"),
        ogrn=_ogrn("122000304520"),
        registration_date=date(2022, 2, 14),
        employees=9,
        start_revenue=1_450_000,
        trend=0.002,
        margin=0.13,
        volatility=0.05,
        declared_debt=1_200_000,
        declared_payment=90_000,
        past_overdue_days=3,
        tax_arrears=0,
        owner_email=OWNER_EMAIL,
        scenario=Scenario(
            2,
            "Одобрение на иных условиях",
            "Сумма велика для выручки: банк предлагает меньшую сумму или более длинный срок",
            ScenarioRequest("express-loan", 9_000_000, 24, "equipment"),
        ),
    ),
    Spec(
        key="s3-tekhnosklad",
        group=Group.SCENARIO,
        profile=RiskProfile.STRONG,
        legal_form="ooo",
        okved="46.69",
        name="ООО «ТехноСклад»",
        head=Person("Волков Андрей Сергеевич", "male"),
        founders=_founder((OWNER, 60), (Person("Волков Андрей Сергеевич", "male"), 40)),
        inn=_inn("000304669"),
        ogrn=_ogrn("117000304669"),
        registration_date=date(2017, 9, 5),
        employees=52,
        start_revenue=7_100_000,
        trend=0.006,
        margin=0.09,
        volatility=0.04,
        declared_debt=6_000_000,
        declared_payment=320_000,
        past_overdue_days=0,
        tax_arrears=0,
        owner_email=OWNER_EMAIL,
        scenario=Scenario(
            3,
            "Нужны уточнения",
            "Инвестиционный кредит под залог без описания залога и отчётности: банк просит дополнить, "
            "после дополнения — предодобрение",
            ScenarioRequest("investment", 15_000_000, 48, "equipment", has_collateral=True),
        ),
    ),
    Spec(
        key="s4-vektor-logistik",
        group=Group.SCENARIO,
        profile=RiskProfile.BORDERLINE,
        legal_form="ooo",
        okved="49.41",
        name="ООО «Вектор Логистик»",
        head=Person("Голубев Дмитрий Андреевич", "male"),
        founders=_founder((OWNER, 100)),
        inn=_inn("000304941"),
        ogrn=_ogrn("123000304941"),
        registration_date=date(2023, 3, 20),
        employees=18,
        start_revenue=2_900_000,
        trend=-0.012,
        margin=0.035,
        volatility=0.08,
        declared_debt=3_000_000,
        declared_payment=210_000,
        bureau_debt=4_500_000,  # в БКИ долга больше, чем указал клиент
        bureau_payment=290_000,
        past_overdue_days=45,
        tax_arrears=85_000,
        owner_email=OWNER_EMAIL,
        scenario=Scenario(
            4,
            "Ручная проверка менеджером",
            "Пограничный риск: падающая выручка, прошлая просрочка 45 дней, долг больше заявленного — "
            "решение принимает менеджер",
            ScenarioRequest("working-capital", 6_000_000, 18, "working_capital"),
        ),
    ),
    Spec(
        key="s5-ip-sokolova",
        group=Group.SCENARIO,
        profile=RiskProfile.STOPPED,
        legal_form="ip",
        okved="47.71",
        name="ИП Соколова Анна Викторовна",
        head=OWNER,
        inn=_inn("0003047710"),
        ogrn=_ogrn("32100000304771"),
        registration_date=date(2021, 6, 1),
        employees=5,
        start_revenue=1_050_000,
        trend=-0.02,
        margin=-0.02,
        volatility=0.08,
        declared_debt=700_000,
        declared_payment=60_000,
        bureau_debt=950_000,
        bureau_payment=85_000,
        past_overdue_days=120,
        current_overdue_days=120,
        current_overdue_amount=450_000,
        tax_arrears=310_000,
        owner_email=OWNER_EMAIL,
        scenario=Scenario(
            5,
            "Отказ с объяснением",
            "Текущая просрочка 120 дней в БКИ и налоговый долг — стоп-факторы: отказ с причинами "
            "и советами, что исправить",
            ScenarioRequest("express-loan", 2_000_000, 24, "working_capital"),
        ),
    ),
    Spec(
        key="s6-gorizont-stroy",
        group=Group.SCENARIO,
        profile=RiskProfile.MODERATE,
        legal_form="ooo",
        okved="41.20",
        name="ООО «Горизонт Строй»",
        head=Person("Фёдоров Виктор Игоревич", "male"),
        founders=_founder((OWNER, 100)),
        inn=_inn("000304120"),
        ogrn=_ogrn("120000304120"),
        registration_date=date(2020, 8, 17),
        employees=27,
        start_revenue=3_900_000,
        trend=0.001,
        margin=0.08,
        volatility=0.06,
        declared_debt=2_000_000,
        declared_payment=140_000,
        past_overdue_days=0,
        tax_arrears=0,
        owner_email=OWNER_EMAIL,
        behaviors={"credit_bureau": Behavior.UNAVAILABLE},
        scenario=Scenario(
            6,
            "Источник недоступен",
            "Бюро кредитных историй не отвечает: заявка ждёт повтора, а затем уходит менеджеру — "
            "и не теряется",
            ScenarioRequest("overdraft", 3_000_000, 12, "cash_gap"),
        ),
    ),
)

# Демо-компании прошлой версии кабинета: в мире — ради записей реестров и БКИ; в БД их заводит
# app/cli/seed.py (seed_companies) вместе с демо-пользователем
_LEGACY_PROFILES = {
    "Кофейня «Зерно»": RiskProfile.MODERATE,
    "ООО «СтройДом»": RiskProfile.STRONG,
    "Магазин «Уют»": RiskProfile.BORDERLINE,
}


def legacy_specs() -> tuple[Spec, ...]:
    specs = []
    for number, company in enumerate(DEMO_COMPANIES, start=1):
        specs.append(
            Spec(
                key=f"legacy-{number}",
                group=Group.LEGACY,
                profile=_LEGACY_PROFILES[company["name"]],
                legal_form=company["legal_form"].value,
                okved=company["okved"],
                name=company["name"],
                inn=company["inn"],
                ogrn=company["ogrn"],
                registration_date=company["registration_date"],
                employees=company["employees_count"],
                finances=tuple(
                    FinanceMonth(month, revenue, profit) for month, revenue, profit in company["finances"]
                ),
                declared_debt=company["existing_debt"],
                declared_payment=company["monthly_debt_payment"],
            )
        )
    return tuple(specs)


def _member(key: str, role: str, can_submit: bool, position: str | None = None) -> Membership:
    return Membership(key, role, can_submit, position)


SCENARIO_KEYS = tuple(spec.key for spec in SCENARIO_SPECS)

TEST_ACCOUNTS: tuple[Account, ...] = (
    Account(
        OWNER_EMAIL,
        OWNER.full_name,
        "client",
        "Собственник всех компаний сценариев: готовит и подаёт заявки, принимает предложения, подписывает",
        tuple(_member(key, "owner", True, "Собственник") for key in SCENARIO_KEYS),
        is_test_account=True,
    ),
    Account(
        f"accountant@{TEST_DOMAIN}",
        "Лебедева Ирина Сергеевна",
        "client",
        "Бухгалтер: готовит заявки и отвечает на уточнения; отправить может только в «ТехноСклад», "
        "где у неё есть полномочие",
        (
            _member("s1-severny-khleb", "accountant", False, "Главный бухгалтер"),
            _member("s3-tekhnosklad", "accountant", True, "Финансовый директор"),
        ),
        is_test_account=True,
    ),
    Account(
        f"employee@{TEST_DOMAIN}",
        "Новиков Павел Андреевич",
        "client",
        "Сотрудник: готовит черновики и отвечает на уточнения, отправить заявку не может",
        (
            _member("s2-motor-servis", "employee", False, "Менеджер по закупкам"),
            _member("s6-gorizont-stroy", "employee", False, "Инженер ПТО"),
        ),
        is_test_account=True,
    ),
    Account(
        f"manager@{TEST_DOMAIN}",
        "Козлова Мария Игоревна",
        "manager",
        "Менеджер банка: очередь ручной проверки, решение с комментарием, запрос уточнений",
        is_test_account=True,
    ),
    Account(
        f"manager2@{TEST_DOMAIN}",
        "Морозов Олег Викторович",
        "manager",
        "Второй менеджер: показать, что двое не примут решение по одной заявке одновременно",
        is_test_account=True,
    ),
    Account(
        f"analyst@{TEST_DOMAIN}",
        "Виноградова Елена Александровна",
        "analyst",
        "Кредитный аналитик: все заявки, скоринг, журнал аудита, версии правил",
        is_test_account=True,
    ),
)
