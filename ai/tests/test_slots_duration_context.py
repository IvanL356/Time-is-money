"""Loan duration, company age and optional profile facts have separate roles."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from credit_intent.slots import extract_profile_slots, extract_slots


@pytest.mark.parametrize(
    "text,age",
    [
        ("бизнесу 3 года", 36),
        ("3 года в бизнесе", 36),
        ("работаем полгода", 6),
        ("ООО существует уже 5 лет", 60),
        ("ИП 14 месяцев", 14),
        ("компания открыта 8 месяцев назад", 8),
    ],
)
def test_business_age_does_not_imply_loan_term(text, age):
    slots = extract_slots(text)["slots"]
    assert slots["business_age_months"] == age
    assert slots["term_months"] is None


@pytest.mark.parametrize(
    "text,term",
    [
        ("на год", 12),
        ("на 2 года", 24),
        ("срок 24 месяца", 24),
        ("период 36 месяцев", 36),
        ("на полгода", 6),
        ("24 месяца", 24),
        ("Бизнесу 3 года, нужен кредит на 12 месяцев", 12),
        ("3 года в бизнесе, кредит на полгода", 6),
        ("Работаем полгода, деньги на год", 12),
    ],
)
def test_explicit_loan_term_is_retained(text, term):
    assert extract_slots(text)["slots"]["term_months"] == term


@pytest.mark.parametrize(
    "text",
    [
        "выручка за 3 года 15 млн",
        "годовая выручка за 12 месяцев 24 млн",
        "выручка за последние 12 месяцев 24 млн",
        "оборот последние 6 месяцев 3 млн",
        "в 2024 году открыли магазин",
        "обороты с 2023 года выросли",
        "магазин открыт 8 месяцев назад",
    ],
)
def test_reporting_period_and_calendar_year_are_not_loan_term(text):
    assert extract_slots(text)["slots"]["term_months"] is None


@pytest.mark.parametrize(
    "text",
    [
        "ООО, нужен кредит на 2 года",
        "ИП хочет кредит на полгода",
        "компания просит деньги на 12 месяцев",
    ],
)
def test_company_name_does_not_turn_loan_term_into_age(text):
    assert extract_slots(text)["slots"]["business_age_months"] is None


@pytest.mark.parametrize(
    "value,expected",
    [
        ("A", "A"),
        ("B", "B"),
        ("C", "C"),
        ("D", "D"),
        ("А", "A"),
        ("В", "B"),
        ("С", "C"),
        ("Д", "D"),
    ],
)
def test_explicit_rating_is_normalized(value, expected):
    assert extract_profile_slots(f"Кредитный рейтинг: {value}") == {
        "credit_rating": expected
    }


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Я ИП, нужна закупка", "ip"),
        ("У нас ООО", "ooo"),
        ("Мы ПАО", "ao"),
        ("акционерное общество", "ao"),
    ],
)
def test_explicit_legal_form(text, expected):
    assert extract_profile_slots(text) == {"legal_form": expected}


@pytest.mark.parametrize(
    "text",
    [
        "бизнесу 3 года",
        "рейтинг неизвестен",
        "план A",
        "рейтинг AAA",
        "нет рейтинга А",
        "не ИП",
        "не являюсь ИП",
    ],
)
def test_missing_optional_facts_are_not_fabricated_or_required(text):
    assert extract_profile_slots(text) == {}
    assert "credit_rating" not in extract_slots(text)["missing_slots"]
    assert "legal_form" not in extract_slots(text)["missing_slots"]


def test_ambiguous_legal_form_stays_unknown():
    assert extract_profile_slots("ИП или ООО") == {}
