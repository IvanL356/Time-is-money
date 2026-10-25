"""Train a TF-IDF + LinearSVC intent classifier and dump metrics."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import joblib
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from .dataset import default_data_dir
from .labels import INTENT_LABELS

RANDOM_STATE = 20260928


def build_pipeline() -> Pipeline:
    word = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 2),
        min_df=2,
        max_features=40000,
        sublinear_tf=True,
    )
    char = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=3,
        max_features=50000,
        sublinear_tf=True,
    )
    clf = CalibratedClassifierCV(
        LinearSVC(C=1.2, class_weight="balanced", random_state=RANDOM_STATE),
        method="sigmoid",
        cv=3,
    )
    return Pipeline(
        [
            ("features", FeatureUnion([("word", word), ("char", char)])),
            ("clf", clf),
        ]
    )


def majority_baseline(y_train: pd.Series, y_test: pd.Series) -> float:
    majority = Counter(y_train).most_common(1)[0][0]
    pred = [majority] * len(y_test)
    return float(f1_score(y_test, pred, average="macro", labels=list(INTENT_LABELS)))


def train_and_eval(data_dir: Path, models_dir: Path) -> dict:
    train_df = pd.read_csv(data_dir / "intent_train.csv")
    test_df = pd.read_csv(data_dir / "intent_test.csv")
    pipeline = build_pipeline()
    pipeline.fit(train_df["text"], train_df["label"])
    pred = pipeline.predict(test_df["text"])
    proba = pipeline.predict_proba(test_df["text"])
    labels = list(INTENT_LABELS)
    macro_f1 = float(f1_score(test_df["label"], pred, average="macro", labels=labels))
    accuracy = float((pred == test_df["label"]).mean())
    baseline = majority_baseline(train_df["label"], test_df["label"])
    report = classification_report(
        test_df["label"], pred, labels=labels, digits=3, output_dict=True
    )
    matrix = confusion_matrix(test_df["label"], pred, labels=labels).tolist()
    confidences = proba.max(axis=1)
    gold_path = data_dir / "intent_gold.csv"
    gold_metrics: dict | None = None
    if gold_path.exists():
        gold_df = pd.read_csv(gold_path)
        gold_pred = pipeline.predict(gold_df["text"])
        gold_metrics = {
            "n_gold": int(len(gold_df)),
            "accuracy": float((gold_pred == gold_df["label"]).mean()),
            "macro_f1": float(
                f1_score(gold_df["label"], gold_pred, average="macro", labels=labels)
            ),
            "classification_report": classification_report(
                gold_df["label"], gold_pred, labels=labels, digits=3, output_dict=True
            ),
            "confusion_matrix": confusion_matrix(
                gold_df["label"], gold_pred, labels=labels
            ).tolist(),
        }
    metrics = {
        "n_train": int(len(train_df)),
        "n_test": int(len(test_df)),
        "labels": labels,
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "majority_baseline_macro_f1": baseline,
        "lift_over_baseline": macro_f1 - baseline,
        "mean_confidence": float(confidences.mean()),
        "classification_report": report,
        "confusion_matrix": matrix,
        "gold": gold_metrics,
    }
    models_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, models_dir / "intent_classifier.joblib")
    (models_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    gold_f1 = float(gold_metrics["macro_f1"]) if gold_metrics else None
    print(
        "MODEL_TRAINED "
        f"accuracy={accuracy:.3f} macro_f1={macro_f1:.3f} "
        f"baseline={baseline:.3f} lift={macro_f1 - baseline:.3f}"
        + (f" gold_macro_f1={gold_f1:.3f}" if gold_f1 is not None else "")
    )
    if macro_f1 <= baseline + 0.15:
        raise SystemExit("macro-F1 did not beat majority baseline by 0.15")
    if macro_f1 < 0.85:
        raise SystemExit("macro-F1 below 0.85 on holdout")
    if gold_f1 is not None and gold_f1 < 0.75:
        raise SystemExit("gold-set macro-F1 below 0.75")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    parser.add_argument(
        "--models-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "models",
    )
    args = parser.parse_args()
    train_and_eval(args.data_dir, args.models_dir)


if __name__ == "__main__":
    main()
