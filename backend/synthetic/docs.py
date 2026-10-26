"""Таблицы для docs/TEST_DATA.md — из того же мира, что заливается в БД и отвечает в моках.

Блок стоит между метками BEGIN_MARK и END_MARK; тест сверяет его с генератором, поэтому
ИНН и учётные записи в документации всегда настоящие (для seed по умолчанию).
"""

from pathlib import Path

from synthetic.model import Group, World

DOC = Path(__file__).resolve().parents[1] / "docs" / "TEST_DATA.md"
BEGIN_MARK = "<!-- test-data:begin (python -m synthetic docs --write) -->"
END_MARK = "<!-- test-data:end -->"

ROLE_TITLES = {"client": "клиент", "manager": "менеджер банка", "analyst": "кредитный аналитик"}
MEMBER_TITLES = {"owner": "собственник", "accountant": "бухгалтер", "employee": "сотрудник"}
PROFILE_TITLES = {
    "strong": "сильный",
    "moderate": "средний",
    "borderline": "пограничный",
    "weak": "слабый",
    "stopped": "стоп-фактор",
}
STATUS_TITLES = {"liquidating": "ликвидируется", "liquidated": "ликвидирована", "bankruptcy": "банкротство"}
BEHAVIOR_TITLES = {
    ("registry", "timeout"): "реестр отвечает дольше таймаута",
    ("transparent_business", "invalid"): "«Прозрачный бизнес» отвечает не по контракту",
    ("credit_bureau", "unavailable"): "бюро кредитных историй всегда недоступно",
}


def rub(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def _company_names(world: World) -> dict[str, str]:
    return {company.key: company.name for company in world.companies}


def accounts_table(world: World) -> str:
    names = _company_names(world)
    rows = ["| Логин | Кто это | Роль | Компании |", "|---|---|---|---|"]
    for account in world.accounts:
        if not account.is_test_account:
            continue
        companies = "; ".join(
            f"{names[m.company_key]} — {MEMBER_TITLES[m.role]}"
            + (", может подавать" if m.can_submit and m.role != "owner" else "")
            for m in account.memberships
        )
        rows.append(
            f"| `{account.email}` | {account.full_name}: {account.title} | {ROLE_TITLES[account.role]} "
            f"| {companies or '—'} |"
        )
    return "\n".join(rows)


def scenarios_table(world: World) -> str:
    rows = [
        "| № | Сценарий | Компания | ИНН | Что подать | Ожидаемый результат |",
        "|---|---|---|---|---|---|",
    ]
    scenario_companies = sorted(
        (company for company in world.companies if company.scenario),
        key=lambda company: company.scenario.number,
    )
    for company in scenario_companies:
        scenario, request = company.scenario, company.scenario.request
        what = (
            f"`{request.product_slug}`, {rub(request.amount)}, {request.term_months} мес., "
            f"цель `{request.purpose}`"
        )
        if request.has_collateral:
            what += ", с залогом"
        rows.append(
            f"| {scenario.number} | {scenario.title} | {company.name} | `{company.inn}` "
            f"| {what} | {scenario.expected} |"
        )
    return "\n".join(rows)


def companies_table(world: World, group: Group) -> str:
    rows = ["| Компания | ИНН | Профиль риска | Особенность |", "|---|---|---|---|"]
    for company in world.companies:
        if company.group != group:
            continue
        notes = [BEHAVIOR_TITLES[(source, behavior.value)] for source, behavior in company.behaviors.items()]
        if company.registry.status != "active":
            notes.append(f"в реестре: {STATUS_TITLES[company.registry.status]}")
        rows.append(
            f"| {company.name} | `{company.inn}` | {PROFILE_TITLES[company.risk_profile.value]} "
            f"| {'; '.join(notes) or '—'} |"
        )
    return "\n".join(rows)


def generated_block(world: World) -> str:
    clients = [company for company in world.companies if company.group == Group.CLIENT]
    return "\n".join(
        [
            BEGIN_MARK,
            "",
            f"Мир для seed `{world.seed}`, данные на {world.as_of:%d.%m.%Y}: "
            f"компаний — {len(world.companies)}, "
            f"учётных записей — {len(world.accounts)} (и демо-пользователь прошлой версии).",
            "",
            "### Тестовые учётные записи",
            "",
            accounts_table(world),
            "",
            "### Компании сценариев",
            "",
            scenarios_table(world),
            "",
            "### Демо-компании прошлой версии (демо-пользователь)",
            "",
            companies_table(world, Group.LEGACY),
            "",
            "### Компании только в реестрах — завести в кабинете самому",
            "",
            "Их знают моки ЕГРЮЛ/ЕГРИП, ФНС и БКИ, но в банке их ещё нет: зарегистрируйтесь и добавьте "
            "компанию с этим ИНН.",
            "",
            companies_table(world, Group.PROSPECT),
            "",
            f"### Фоновые клиенты банка ({len(clients)})",
            "",
            "У каждой — свой синтетический собственник `clientNN@synthetic.alfa-credit.test` "
            "(тот же пароль). Нужны для объёма данных: очереди, отчёты, аналитика.",
            "",
            companies_table(world, Group.CLIENT),
            "",
            END_MARK,
        ]
    )


def current_block(text: str) -> str | None:
    start, end = text.find(BEGIN_MARK), text.find(END_MARK)
    if start == -1 or end == -1:
        return None
    return text[start : end + len(END_MARK)]
