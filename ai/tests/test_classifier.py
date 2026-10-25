from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.dataset import generate_rows, split_rows  # noqa: E402
from credit_intent.labels import INTENT_LABELS  # noqa: E402
from credit_intent.predict import CreditIntentClassifier  # noqa: E402

MODEL = ROOT / "models" / "intent_classifier.joblib"
METRICS = ROOT / "models" / "metrics.json"

SMOKE = [
    ("нужны деньги на закупку товара 800 тысяч, это оборотка", "working_capital"),
    ("покупаем станок и делаем ремонт цеха, инвестиционный", "investment"),
    ("нужен овердрафт к расчётному счёту, зарплата в пятницу", "overdraft"),
    ("перекредитовать действующий кредит из другого банка", "refinance"),
    ("какие кредиты есть для ип, заявку пока не подаём", "consultation"),
]


def test_generator_is_balanced_and_unique() -> None:
    rows = generate_rows(n_per_class=40, seed=1)
    labels = [row["label"] for row in rows]
    assert set(labels) == set(INTENT_LABELS)
    assert all(labels.count(label) == 40 for label in INTENT_LABELS)
    assert len({row["text"] for row in rows}) == len(rows)
    train, test = split_rows(rows, seed=1, holdout_frac=0.2)
    assert len(train) + len(test) == len(rows)
    assert {row["label"] for row in test} == set(INTENT_LABELS)


def test_empty_text_rejected() -> None:
    if not MODEL.exists():
        pytest.skip("model not trained yet")
    clf = CreditIntentClassifier(MODEL)
    with pytest.raises(ValueError):
        clf.predict("   ")


def test_payload_contract_and_smoke() -> None:
    if not MODEL.exists():
        pytest.skip("model not trained yet")
    clf = CreditIntentClassifier(MODEL)
    for text, expected in SMOKE:
        payload = clf.predict(text)
        assert payload["intent"] == expected
        assert 0.0 <= payload["confidence"] <= 1.0
        assert payload["title"]
        assert payload["product_hint"]
        assert set(payload["scores"]) == set(INTENT_LABELS)
        assert abs(sum(payload["scores"].values()) - 1.0) < 1e-6
        assert len(payload["top2"]) == 2
        assert payload["backend"] == "linearsvc"


def test_metrics_file_beats_baseline() -> None:
    if not METRICS.exists():
        pytest.skip("metrics not written yet")
    metrics = json.loads(METRICS.read_text(encoding="utf-8"))
    assert metrics["macro_f1"] >= 0.85
    assert metrics["macro_f1"] >= metrics["majority_baseline_macro_f1"] + 0.15
    assert metrics["n_train"] >= 800
    assert metrics["n_test"] >= 200
    assert metrics["gold"]["macro_f1"] >= 0.75
    assert metrics["gold"]["n_gold"] >= 30
