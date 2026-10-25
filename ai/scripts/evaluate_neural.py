"""One-time independent test of frozen models; never selects training checkpoints."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
EVALUATION = ROOT / "data/evaluation"
LABELS = ["working_capital", "investment", "overdraft", "refinance", "consultation"]
BASELINE_NEURAL = ROOT.parent / "ml-credit-intent-transformer/models/rubert-tiny2-intent"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return re.sub(r"[^\w]+", " ", text).strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def portable_path(path: Path) -> str:
    path = path.resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def verify_seal(directory: Path = EVALUATION) -> list[dict]:
    manifest = json.loads((directory / "manifest.json").read_text())
    for filename, expected in manifest["files"].items():
        if sha256(directory / filename) != expected:
            raise ValueError(f"sealed file changed: {filename}")
    lines = (directory / "heldout_ru_v1.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    counts = Counter(row["label"] for row in rows if row["suite"] == "single_intent")
    if counts != manifest["labels"] or min(counts.values()) < 20:
        raise ValueError("class balance/count mismatch")
    keys = [normalize(row["text"]) for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate heldout text")
    return rows


def check_leakage(rows: list[dict], csv_paths: list[Path]) -> dict:
    """Read training text only for overlap detection, never for test generation."""
    test = {normalize(row["text"]) for row in rows}
    files = {}
    for path in csv_paths:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            train = {normalize(row["text"]) for row in csv.DictReader(handle)}
        overlap = test & train
        if overlap:
            raise ValueError(
                f"heldout leakage into {path.name}: {len(overlap)} normalized duplicates"
            )
        files[portable_path(path)] = {
            "sha256": sha256(path),
            "unique_texts": len(train),
            "exact_normalized_overlap": 0,
        }
    return files


def summarize(rows: list[dict], predictions: list[dict]) -> dict:
    import numpy as np
    from sklearn.metrics import (
        accuracy_score,
        classification_report,
        confusion_matrix,
        f1_score,
    )

    indexes = [i for i, row in enumerate(rows) if row["suite"] == "single_intent"]
    truth = [rows[i]["label"] for i in indexes]
    pred = [predictions[i]["intent"] for i in indexes]
    confidence = np.array([predictions[i]["confidence"] for i in indexes])
    correct = np.array([t == p for t, p in zip(truth, pred)])
    accepted = np.array([not predictions[i]["needs_clarification"] for i in indexes])
    ece = 0.0
    for low in np.arange(0, 1, 0.1):
        upper = confidence < low + 0.1 if low < 0.9 else confidence <= 1
        mask = (confidence >= low) & upper
        if mask.any():
            difference = abs(correct[mask].mean() - confidence[mask].mean())
            ece += float(mask.mean() * difference)
    probabilities = np.array([
        [predictions[i]["scores"].get(label, 0) for label in LABELS]
        for i in indexes
    ])
    onehot = np.array([[int(label == target) for label in LABELS] for target in truth])
    clarify = [i for i, row in enumerate(rows) if row["suite"] == "clarification"]
    errors = [
        {
            "id": rows[i]["id"],
            "expected": rows[i]["label"],
            "predicted": predictions[i]["intent"],
            "confidence": predictions[i]["confidence"],
        }
        for i in indexes
        if rows[i]["label"] != predictions[i]["intent"]
    ]
    return {
        "n": len(truth),
        "accuracy": float(accuracy_score(truth, pred)),
        "macro_f1": float(f1_score(
            truth, pred, labels=LABELS, average="macro", zero_division=0
        )),
        "per_class": classification_report(
            truth, pred, labels=LABELS, output_dict=True, zero_division=0
        ),
        "confusion_matrix": {
            "labels": LABELS,
            "rows_true_columns_predicted": confusion_matrix(
                truth, pred, labels=LABELS
            ).tolist(),
        },
        "calibration": {
            "ece_10_equal_width": ece,
            "multiclass_brier": float(((probabilities - onehot) ** 2).sum(axis=1).mean()),
        },
        "selective": {
            "coverage": float(accepted.mean()),
            "accepted": int(accepted.sum()),
            "accuracy": float(correct[accepted].mean()) if accepted.any() else None,
        },
        "clarification_suite": {
            "n": len(clarify),
            "flagged": sum(bool(predictions[i]["needs_clarification"]) for i in clarify),
        },
        "errors": errors,
    }


def evaluate(name: str, model_path: Path, rows: list[dict], kind: str) -> dict:
    started = time.perf_counter()
    if kind == "linear":
        from credit_intent.predict import CreditIntentClassifier

        predictor = CreditIntentClassifier(model_path)
    else:
        import torch
        from credit_intent_transformer.predict import CreditIntentTransformer

        torch.set_num_threads(4)
        predictor = CreditIntentTransformer(model_path, device=torch.device("cpu"))
        if name == "previous_neural":
            # Preserve the original model's deployed abstention policy.
            predictor.confidence_threshold = 0.45
            predictor.margin_threshold = 0.0
    load_seconds = time.perf_counter() - started
    start = time.perf_counter()
    predictions = [predictor.predict(row["text"]) for row in rows]
    elapsed = time.perf_counter() - start
    files = (
        [model_path] if model_path.is_file()
        else sorted(path for path in model_path.iterdir() if path.is_file())
    )
    result = summarize(rows, predictions)
    result.update({
        "name": name,
        "model": portable_path(model_path),
        "artifact_sha256": {path.name: sha256(path) for path in files},
        "clarification_policy": {
            "confidence_threshold": getattr(predictor, "confidence_threshold", 0.55),
            "margin_threshold": getattr(predictor, "margin_threshold", 0.18),
            "consultation_always_clarifies": True,
        },
        "timing": {
            "load_seconds": load_seconds,
            "predict_seconds": elapsed,
            "mean_ms": elapsed / len(rows) * 1000,
            "device": "cpu",
            "threads": 4,
        },
        "predictions": [
            {"id": row["id"], **prediction}
            for row, prediction in zip(rows, predictions)
        ],
    })
    return result


def verify_report(path: Path, baseline_override: Path | None = None) -> None:
    report = json.loads(path.read_text())
    verify_seal()
    if report["heldout_sha256"] != sha256(EVALUATION / "heldout_ru_v1.jsonl"):
        raise ValueError("report test hash mismatch")
    for relative_path, metadata in report["leakage"].items():
        if sha256(ROOT / relative_path) != metadata["sha256"]:
            raise ValueError(f"training/dev data changed since evaluation: {relative_path}")
    if len(report["models"]) != 3:
        raise ValueError("three-model comparison missing")
    for model in report["models"]:
        model_path = ROOT / model["model"]
        if model["name"] == "previous_neural" and baseline_override is not None:
            model_path = baseline_override
        for filename, digest in model["artifact_sha256"].items():
            artifact = model_path if model_path.is_file() else model_path / filename
            if sha256(artifact) != digest:
                raise ValueError(f'evaluated model changed: {model["name"]}')
        if model["n"] != 125 or len(model["predictions"]) != 135:
            raise ValueError("incomplete model report")
    print("FROZEN COMPARISON VERIFIED")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-data", action="store_true")
    parser.add_argument("--verify-report", type=Path)
    parser.add_argument(
        "--baseline-neural", type=Path,
        help="Original checkpoint; also overrides its location when verifying a report",
    )
    parser.add_argument("--candidate", type=Path, default=ROOT / "models/rubert-tiny2-v2")
    parser.add_argument(
        "--frozen", action="store_true",
        help="Confirm training and calibration are frozen before revealing holdout results",
    )
    args = parser.parse_args()
    rows = verify_seal()
    leakage = check_leakage(rows, sorted((ROOT / "data").rglob("*.csv")))
    if args.verify_report:
        verify_report(args.verify_report, args.baseline_neural)
        return
    if args.verify_data:
        print("SEALED DATA VERIFIED", json.dumps(
            {"n": len(rows), "leakage": leakage}, ensure_ascii=False
        ))
        return
    if not args.frozen:
        parser.error("require --frozen after training owner confirms final artifacts")
    output = EVALUATION / "comparison.json"
    if output.exists():
        parser.error("comparison already exists; do not iterate training against disclosed heldout")
    models = [
        evaluate("previous_neural", args.baseline_neural or BASELINE_NEURAL, rows, "neural"),
        evaluate("linearsvc", ROOT / "models/intent_classifier.joblib", rows, "linear"),
        evaluate("rubert_tiny2_v2", args.candidate, rows, "neural"),
    ]
    report = {
        "heldout_sha256": sha256(EVALUATION / "heldout_ru_v1.jsonl"),
        "leakage": leakage,
        "limitations": [
            "author-written synthetic test, not real user traffic",
            "no tuning allowed against these results",
            "CPU mean includes tokenizer; model initialization separate",
        ],
        "models": models,
    }
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    keys = ["accuracy", "macro_f1", "selective", "calibration", "clarification_suite", "timing"]
    for item in models:
        print(item["name"], json.dumps({key: item[key] for key in keys}))
    verify_report(output)


if __name__ == "__main__":
    main()
