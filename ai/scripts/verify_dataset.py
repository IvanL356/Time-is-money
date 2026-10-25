#!/usr/bin/env python3
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.labels import INTENT_LABELS  # noqa: E402


def load(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> None:
    data = ROOT / "data"
    all_rows = load(data / "intent_all.csv")
    train = load(data / "intent_train.csv")
    test = load(data / "intent_test.csv")
    if len(all_rows) < 1500:
        raise SystemExit(f"too few rows: {len(all_rows)}")
    if len(train) + len(test) != len(all_rows):
        raise SystemExit("train+test size mismatch")
    counts = Counter(row["label"] for row in all_rows)
    if set(counts) != set(INTENT_LABELS):
        raise SystemExit(f"label set mismatch: {sorted(counts)}")
    if min(counts.values()) < 200:
        raise SystemExit(f"class too small: {counts}")
    test_counts = Counter(row["label"] for row in test)
    if min(test_counts.values()) < 30:
        raise SystemExit(f"holdout too small: {test_counts}")
    texts = [row["text"].strip() for row in all_rows]
    if any(len(text) < 12 for text in texts):
        raise SystemExit("found too-short utterance")
    if len(set(texts)) < 0.9 * len(texts):
        raise SystemExit("too many duplicate texts")
    gold = load(data / "intent_gold.csv")
    if len(gold) < 30:
        raise SystemExit(f"gold set too small: {len(gold)}")
    gold_counts = Counter(row["label"] for row in gold)
    if set(gold_counts) != set(INTENT_LABELS):
        raise SystemExit(f"gold labels mismatch: {sorted(gold_counts)}")
    print(
        "DATASET_OK "
        f"rows={len(all_rows)} train={len(train)} test={len(test)} "
        f"labels={dict(counts)}"
    )


if __name__ == "__main__":
    main()
