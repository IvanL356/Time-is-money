"""Документы после принятия предложения: кредитный договор и график платежей.

В прототипе это текстовые заглушки на синтетических данных — с пометкой, что юридической силы
у них нет. Содержимое детерминировано по условиям предложения: хеш документа фиксирует, что
именно клиент подписал (docs/assumptions.md, A15).
"""

from dataclasses import dataclass
from datetime import date

from app.core.money import format_rate, format_rub

PROTOTYPE_MARK = (
    "ДОКУМЕНТ СФОРМИРОВАН В ПРОТОТИПЕ НА СИНТЕТИЧЕСКИХ ДАННЫХ И НЕ ИМЕЕТ ЮРИДИЧЕСКОЙ СИЛЫ. "
    "Подписание и выдача смоделированы."
)


@dataclass(frozen=True)
class AgreementTerms:
    number: str  # номер заявки
    issued_on: date
    borrower: str  # название компании
    inn: str | None
    ogrn: str | None
    product: str
    amount: int
    term_months: int
    rate: float
    monthly_payment: int
    total_payment: int
    decision_id: str
    policy_version: str | None


@dataclass(frozen=True)
class ScheduleLine:
    month: int
    payment: int
    principal: int
    interest: int
    balance: int


def agreement_text(terms: AgreementTerms) -> str:
    lines = [
        PROTOTYPE_MARK,
        "",
        f"КРЕДИТНЫЙ ДОГОВОР № {terms.number}",
        f"Дата: {terms.issued_on:%d.%m.%Y}",
        "",
        "Кредитор: Банк (прототип кредитного кабинета).",
        f"Заёмщик: {terms.borrower}"
        + (f", ИНН {terms.inn}" if terms.inn else "")
        + (f", ОГРН {terms.ogrn}" if terms.ogrn else "")
        + ".",
        "",
        "1. Предмет договора",
        f"1.1. Кредитор предоставляет Заёмщику кредит «{terms.product}» на сумму {format_rub(terms.amount)}.",
        f"1.2. Срок кредита — {terms.term_months} мес. Ставка — {format_rate(terms.rate)} годовых.",
        "",
        "2. Погашение",
        f"2.1. Ежемесячный аннуитетный платёж — {format_rub(terms.monthly_payment)}, последний платёж "
        "закрывает остаток долга.",
        f"2.2. Всего к выплате — {format_rub(terms.total_payment)}; "
        f"переплата — {format_rub(terms.total_payment - terms.amount)}.",
        "2.3. Даты и суммы платежей — в графике платежей (приложение 1).",
        "",
        "3. Основание",
        f"3.1. Решение банка {terms.decision_id}"
        + (f" по кредитной политике {terms.policy_version}" if terms.policy_version else "")
        + ".",
        "",
        "4. Подписание",
        "4.1. Договор подписывается в кабинете клиента. Подпись фиксирует хеш этого текста: "
        "изменить подписанный документ незаметно нельзя.",
    ]
    return "\n".join(lines) + "\n"


def schedule_csv(lines: list[ScheduleLine]) -> str:
    """График платежей — CSV с разделителем «;», как его открывает Excel в русской локали."""
    rows = ["Месяц;Платёж, ₽;Погашение долга, ₽;Проценты, ₽;Остаток долга, ₽"]
    rows += [f"{line.month};{line.payment};{line.principal};{line.interest};{line.balance}" for line in lines]
    return "\n".join(rows) + "\n"
