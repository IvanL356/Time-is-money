#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.predict import CreditIntentClassifier  # noqa: E402

CASES = [
    ("нужен оборотный кредит 1.5 млн на закупку товара к сезону", "working_capital"),
    ("хочу кредит на печь и ремонт второй точки на 3 года", "investment"),
    ("подключите овердрафт к расчётному счёту на кассовый разрыв", "overdraft"),
    ("хочу рефинансировать кредит из сбера, ставка слишком высокая", "refinance"),
    ("не понимаю какой продукт выбрать, просто расскажите варианты", "consultation"),
]


def main() -> None:
    metrics_path = ROOT / "models" / "metrics.json"
    model_path = ROOT / "models" / "intent_classifier.joblib"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    macro_f1 = float(metrics["macro_f1"])
    baseline = float(metrics["majority_baseline_macro_f1"])
    if macro_f1 < 0.85:
        raise SystemExit(f"macro_f1 too low: {macro_f1}")
    if macro_f1 < baseline + 0.15:
        raise SystemExit(f"no lift over baseline: {macro_f1} vs {baseline}")
    gold = metrics.get("gold") or {}
    gold_f1 = float(gold.get("macro_f1") or 0.0)
    if gold_f1 < 0.75:
        raise SystemExit(f"gold macro_f1 too low: {gold_f1}")
    clf = CreditIntentClassifier(model_path)
    for text, expected in CASES:
        got = clf.predict(text)["intent"]
        if got != expected:
            raise SystemExit(f"case failed: {text!r} -> {got}, expected {expected}")
    print(
        "MODEL_OK "
        f"macro_f1={macro_f1:.3f} baseline={baseline:.3f} "
        f"lift={macro_f1 - baseline:.3f} gold_macro_f1={gold_f1:.3f} "
        f"smoke={len(CASES)}"
    )


if __name__ == "__main__":
    main()
