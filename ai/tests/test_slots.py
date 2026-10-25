from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.predict import CreditIntentClassifier  # noqa: E402
from credit_intent.slots import extract_slots  # noqa: E402

MODEL = ROOT / "models" / "intent_classifier.joblib"


def test_full_phrase_fills_known_fields_and_leaves_rest() -> None:
    parsed = extract_slots(
        "1.5 млн на закупку на год, выручка 800 тысяч, ИП 14 месяцев"
    )
    assert parsed["slots"] == {
        "amount": 1_500_000,
        "term_months": 12,
        "monthly_revenue": 800_000,
        "business_age_months": 14,
        "collateral": None,
        "industry": None,
    }
    assert parsed["missing_slots"] == ["collateral", "industry"]


def test_explicit_absence_is_not_missing() -> None:
    parsed = extract_slots("кофейня без залога на 6 месяцев 500 тысяч")
    assert parsed["slots"]["amount"] == 500_000
    assert parsed["slots"]["term_months"] == 6
    assert parsed["slots"]["collateral"] == "none"
    assert parsed["slots"]["industry"] == "кофейня"
    assert "collateral" not in parsed["missing_slots"]
    assert "industry" not in parsed["missing_slots"]


def test_predict_payload_includes_slots() -> None:
    clf = CreditIntentClassifier(MODEL)
    payload = clf.predict("нужен 1.5 млн на закупку товара к сезону")
    assert payload["slots"]["amount"] == 1_500_000
    assert "term_months" in payload["missing_slots"]
