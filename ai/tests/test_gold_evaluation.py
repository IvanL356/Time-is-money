from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest
from sklearn.metrics import classification_report, f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.labels import INTENT_LABELS  # noqa: E402
from credit_intent.predict import CreditIntentClassifier  # noqa: E402

MODEL = ROOT / "models" / "intent_classifier.joblib"
GOLD = ROOT / "data" / "intent_gold.csv"


def test_gold_dataset_metrics() -> None:
    """Verify that the model achieves >= 0.95 macro-F1 on the independent gold dataset."""
    if not MODEL.exists() or not GOLD.exists():
        pytest.skip("model or gold dataset not found")

    clf = CreditIntentClassifier(MODEL)

    with GOLD.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    assert len(rows) >= 30, "Gold dataset should contain at least 30 samples"

    y_true = [r["label"] for r in rows]
    y_pred = [clf.predict(r["text"])["intent"] for r in rows]

    macro_f1 = f1_score(y_true, y_pred, average="macro")
    assert macro_f1 >= 0.95, f"Gold macro F1 too low: {macro_f1:.4f}"

    report = classification_report(y_true, y_pred, output_dict=True)
    for label in INTENT_LABELS:
        if label in report:
            f1 = report[label]["f1-score"]
            assert f1 >= 0.85, f"F1 for {label} too low on gold set: {f1:.4f}"


def test_contrastive_negation_phrases() -> None:
    """Test phrases with contrastive negation."""
    if not MODEL.exists():
        pytest.skip("model not trained yet")

    clf = CreditIntentClassifier(MODEL)

    cases = [
        ("не станок и не ремонт — именно чтобы закупить сырьё и крутить оборот", "working_capital"),
        ("не товар а капекс — линия фасовки и холодильная камера", "investment"),
        ("не новый лимит а закрыть текущий чужой кредит вашим", "refinance"),
        ("мне не кредит на год а лимит к расчётке который сам закрывается с поступлений", "overdraft"),
        ("не выбирайте за меня покажите плюсы-минусы трёх вариантов", "consultation"),
    ]

    for text, expected in cases:
        res = clf.predict(text)
        assert res["intent"] == expected, f"Failed for {text!r}: got {res['intent']}, expected {expected}"
