from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.slots import extract_slots  # noqa: E402


def test_money_extraction_variants() -> None:
    cases = [
        ("нужно полтора миллиона рублей", 1_500_000),
        ("требуется пол миллиона на закупку", 500_000),
        ("хотим взять 2.5 млн рублей", 2_500_000),
        ("запрашиваем 3,5 миллиона", 3_500_000),
        ("нужно 800 тыс на товар", 800_000),
        ("просим 450к для оборота", 450_000),
        ("сумма 1 200 000 рублей", 1_200_000),
        ("кредит на 350000 руб", 350_000),
    ]
    for text, expected_amount in cases:
        parsed = extract_slots(text)
        assert parsed["slots"]["amount"] == expected_amount, (
            f"Failed on {text!r}: got {parsed['slots']['amount']}, expected {expected_amount}"
        )


def test_term_extraction_variants() -> None:
    cases = [
        ("кредит на полгода", 6),
        ("деньги на 1 год", 12),
        ("срок на 2 года", 24),
        ("период 36 месяцев", 36),
        ("на 3 месяца", 3),
        ("на 5 лет для окупаемости", 60),
    ]
    for text, expected_term in cases:
        parsed = extract_slots(text)
        assert parsed["slots"]["term_months"] == expected_term, (
            f"Failed on {text!r}: got {parsed['slots']['term_months']}, expected {expected_term}"
        )


def test_amount_vs_revenue_disambiguation() -> None:
    text = "нужен 1 млн на 12 месяцев, выручка 3 млн в месяц"
    parsed = extract_slots(text)
    assert parsed["slots"]["amount"] == 1_000_000
    assert parsed["slots"]["monthly_revenue"] == 3_000_000
    assert parsed["slots"]["term_months"] == 12

    text2 = "кредит 200к, оборот 500 тыс в месяц"
    parsed2 = extract_slots(text2)
    assert parsed2["slots"]["amount"] == 200_000
    assert parsed2["slots"]["monthly_revenue"] == 500_000


def test_business_age_extraction() -> None:
    assert extract_slots("ИП 14 месяцев")["slots"]["business_age_months"] == 14
    assert extract_slots("ООО работаем 2 года")["slots"]["business_age_months"] == 24
    assert extract_slots("бизнес открыт 8 месяцев назад")["slots"]["business_age_months"] == 8


def test_collateral_detection() -> None:
    assert extract_slots("хотим кредит без залога")["slots"]["collateral"] == "none"
    assert extract_slots("залога нет совсем")["slots"]["collateral"] == "none"
    assert extract_slots("готовы предоставить залог недвижимости")["slots"]["collateral"] == "yes"
    assert extract_slots("просто нужен кредит")["slots"]["collateral"] is None


def test_industry_detection() -> None:
    assert extract_slots("у нас небольшая пекарня")["slots"]["industry"] == "пекарня"
    assert extract_slots("открываем автосервис")["slots"]["industry"] == "автосервис"
    assert extract_slots("торгуем на wildberries")["slots"]["industry"] == "маркетплейс"
    assert extract_slots("продажи через ozon")["slots"]["industry"] == "маркетплейс"
    assert extract_slots("частная стоматология")["slots"]["industry"] == "стоматология"
    assert extract_slots("сеть салонов красоты")["slots"]["industry"] == "салон красоты"


def test_empty_and_noise_text() -> None:
    res = extract_slots("")
    assert all(v is None for v in res["slots"].values())
    assert len(res["missing_slots"]) == len(res["slots"])

    res2 = extract_slots("привет, как дела?")
    assert all(v is None for v in res2["slots"].values())
    assert len(res2["missing_slots"]) == len(res2["slots"])
