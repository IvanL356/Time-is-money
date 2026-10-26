"""Синтетические документы компании: упрощённая отчётность и выписка по счёту (текст)."""

from synthetic.model import Document, FinanceMonth, RegistryRecord, TaxRecord

MONTHS = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь",
          "ноябрь", "декабрь")  # fmt: skip


def rub(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def financial_statement(inn: str, registry: RegistryRecord, tax: TaxRecord) -> Document:
    profit = tax.revenue - tax.expenses
    content = "\n".join(
        [
            f"Бухгалтерская (финансовая) отчётность за {tax.year} год — упрощённая форма",
            "СИНТЕТИЧЕСКИЕ ДАННЫЕ ДЛЯ ПРОТОТИПА, НЕ ЯВЛЯЮТСЯ ОТЧЁТНОСТЬЮ РЕАЛЬНОЙ ОРГАНИЗАЦИИ",
            "",
            f"Организация: {registry.full_name}",
            f"ИНН: {inn}",
            "",
            "Отчёт о финансовых результатах",
            f"  Выручка:                 {rub(tax.revenue)}",
            f"  Расходы:                 {rub(tax.expenses)}",
            f"  Чистая прибыль (убыток): {rub(profit)}",
            f"  Налоги уплачено:         {rub(tax.taxes_paid)}",
            "",
            f"Среднесписочная численность: {tax.average_headcount}",
        ]
    )
    return Document(
        "financial_statement",
        f"Бухгалтерская отчётность за {tax.year} год",
        f"otchetnost-{tax.year}-{inn}.txt",
        content,
    )


def bank_statement(inn: str, registry: RegistryRecord, finances: tuple[FinanceMonth, ...]) -> Document:
    last = finances[-3:]
    lines = [
        "Выписка по расчётному счёту в другом банке — обороты за 3 месяца",
        "СИНТЕТИЧЕСКИЕ ДАННЫЕ ДЛЯ ПРОТОТИПА",
        "",
        f"Клиент: {registry.full_name}, ИНН {inn}",
        "",
        "Месяц              Поступления        Списания",
    ]
    for month in last:
        title = f"{MONTHS[month.month.month - 1]} {month.month.year}"
        lines.append(f"{title:<18} {rub(month.revenue):>18} {rub(month.revenue - month.profit):>18}")
    return Document(
        "bank_statement",
        "Выписка по счёту за 3 месяца",
        f"vypiska-{inn}.txt",
        "\n".join(lines),
    )
