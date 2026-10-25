from enum import StrEnum


class LegalForm(StrEnum):
    IP = "ip"  # индивидуальный предприниматель
    OOO = "ooo"
    AO = "ao"  # встречается только в условиях продуктов каталога


# Компании в кабинете — только ИП или ООО (решение аналитика)
COMPANY_LEGAL_FORMS = (LegalForm.IP, LegalForm.OOO)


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
