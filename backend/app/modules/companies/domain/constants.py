from enum import StrEnum


class LegalForm(StrEnum):
    IP = "ip"  # индивидуальный предприниматель
    OOO = "ooo"
    AO = "ao"  # встречается только в условиях продуктов каталога


# Компании в кабинете — только ИП или ООО (решение аналитика)
COMPANY_LEGAL_FORMS = (LegalForm.IP, LegalForm.OOO)

# Длина ИНН и ОГРН по форме бизнеса: у ООО ИНН — 10 цифр, ОГРН — 13; у ИП — 12 и 15 (ОГРНИП)
INN_LENGTH = {LegalForm.OOO: 10, LegalForm.IP: 12}
OGRN_LENGTH = {LegalForm.OOO: 13, LegalForm.IP: 15}


class MemberRole(StrEnum):
    """Роль пользователя в компании. Кейс: заявку готовит и подаёт не всегда собственник."""

    OWNER = "owner"  # собственник или генеральный директор: всё, включая подпись
    ACCOUNTANT = "accountant"  # финансовый директор или бухгалтер
    EMPLOYEE = "employee"  # иной сотрудник, уполномоченный работать с банком


MEMBER_ROLE_TITLES = {
    MemberRole.OWNER: "Собственник или руководитель",
    MemberRole.ACCOUNTANT: "Финансовый директор или бухгалтер",
    MemberRole.EMPLOYEE: "Уполномоченный сотрудник",
}


class CompanyPermission(StrEnum):
    """Что участник может делать в кабинете компании. Матрица — domain/permissions.py."""

    VIEW = "view"  # профиль, показатели, заявки и их статусы
    EDIT_PROFILE = "edit_profile"  # менять данные компании
    DELETE = "delete"  # удалить компанию из кабинета
    MANAGE_MEMBERS = "manage_members"  # приглашать сотрудников и давать полномочия
    PREPARE_APPLICATION = "prepare_application"  # черновики заявок и ответы на уточнения
    SUBMIT_APPLICATION = "submit_application"  # отправить заявку в банк
    ACCEPT_OFFER = "accept_offer"  # принять условия банка
    SIGN_DOCUMENTS = "sign_documents"  # подписать договор (имитация)


class BusinessSize(StrEnum):
    MICRO = "micro"  # выручка до 120 млн ₽
    SMALL = "small"  # до 800 млн ₽
    MEDIUM = "medium"  # до 2 млрд ₽
    LARGE = "large"


class Strategy(StrEnum):
    """Стратегия развития: кнопки на дашборде, выбор уходит в консультацию."""

    PROFITABILITY = "profitability"  # «Выйти в плюс»: ПМкМ в минусе
    GROWTH = "growth"  # «Нарастить выручку»: ПМкМ в стабильном плюсе
    BALANCE = "balance"  # «Найти баланс»: ПМкМ нестабилен


STRATEGY_TITLES = {
    Strategy.PROFITABILITY: "Выйти в плюс",
    Strategy.GROWTH: "Нарастить выручку",
    Strategy.BALANCE: "Найти баланс",
}

# Дашборд показывает последние 6 месяцев, по ним же советуем стратегию
FINANCE_MONTHS = 6
# По одному-двум значениям ПМкМ о стабильности не судят — стратегию тогда не советуем
MIN_PMKM_FOR_STRATEGY = 3
# Годовая выручка (для требований продуктов) — по последним 12 месяцам
YEAR_MONTHS = 12


def business_size_by_revenue(annual_revenue: int) -> BusinessSize:
    if annual_revenue <= 120_000_000:
        return BusinessSize.MICRO
    if annual_revenue <= 800_000_000:
        return BusinessSize.SMALL
    if annual_revenue <= 2_000_000_000:
        return BusinessSize.MEDIUM
    return BusinessSize.LARGE
