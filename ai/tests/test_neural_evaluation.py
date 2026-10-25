"""Integrity and metric checks for the independent evaluation oracle."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "evaluate_neural", ROOT / "scripts/evaluate_neural.py"
)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def test_seal_balance_and_no_normalized_training_overlap():
    rows = evaluation.verify_seal()
    assert len(rows) == 135
    evaluation.check_leakage(rows, sorted((ROOT / "data").rglob("*.csv")))


def test_tampering_fails_closed(tmp_path):
    for filename in ["manifest.json", "POLICY.md", "heldout_ru_v1.jsonl"]:
        (tmp_path / filename).write_bytes((evaluation.EVALUATION / filename).read_bytes())
    with (tmp_path / "heldout_ru_v1.jsonl").open("a") as handle:
        handle.write("\n")
    with pytest.raises(ValueError, match="sealed file changed"):
        evaluation.verify_seal(tmp_path)


def test_duplicate_negative_control(tmp_path):
    path = tmp_path / "train.csv"
    path.write_text('text,label\n"ЁЛКА,   кредит!",consultation\n')
    with pytest.raises(ValueError, match="leakage"):
        evaluation.check_leakage([{"text": "елка кредит"}], [path])


def test_known_wrong_prediction_changes_metrics():
    rows = [
        {"id": str(i), "suite": "single_intent", "label": label}
        for i, label in enumerate(evaluation.LABELS)
    ]
    predictions = [
        {
            "intent": label,
            "confidence": 1.0,
            "needs_clarification": False,
            "scores": {label: 1.0},
        }
        for label in evaluation.LABELS
    ]
    good = evaluation.summarize(rows, predictions)
    assert good["macro_f1"] == 1
    assert good["calibration"]["multiclass_brier"] == 0
    predictions[0] = {
        "intent": "investment",
        "confidence": 1.0,
        "needs_clarification": False,
        "scores": {"investment": 1.0},
    }
    bad = evaluation.summarize(rows, predictions)
    assert bad["macro_f1"] < 1
    assert bad["accuracy"] == 0.8
    assert bad["calibration"]["multiclass_brier"] > 0
    assert len(bad["errors"]) == 1
