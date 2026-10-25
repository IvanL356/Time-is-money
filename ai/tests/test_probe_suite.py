from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from credit_intent.predict import CreditIntentClassifier  # noqa: E402
from probe_intents import CASES  # noqa: E402

MODEL = ROOT / "models" / "intent_classifier.joblib"


@pytest.fixture(scope="module")
def classifier() -> CreditIntentClassifier:
    if not MODEL.exists():
        pytest.skip("Model not found")
    return CreditIntentClassifier(MODEL)


@pytest.mark.parametrize("text,expected_intent", CASES)
def test_probe_cases_accuracy(classifier: CreditIntentClassifier, text: str, expected_intent: str) -> None:
    """Every probe utterance should be classified into the expected intent."""
    res = classifier.predict(text)
    assert res["intent"] == expected_intent, (
        f"Probe failed for {text!r}: got {res['intent']} (confidence={res['confidence']:.2f}), "
        f"expected {expected_intent}"
    )
