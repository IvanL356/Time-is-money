from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.dataset import generate_rows, split_rows  # noqa: E402
from credit_intent.labels import INTENT_LABELS  # noqa: E402
from credit_intent.train import build_pipeline  # noqa: E402


def test_dataset_generation_reproducibility() -> None:
    rows1 = generate_rows(n_per_class=10, seed=42)
    rows2 = generate_rows(n_per_class=10, seed=42)
    assert rows1 == rows2
    assert len(rows1) == 50
    assert all(r["text"].strip() for r in rows1)
    assert set(r["label"] for r in rows1) == set(INTENT_LABELS)


def test_stratified_split_balance() -> None:
    rows = generate_rows(n_per_class=20, seed=123)
    train, test = split_rows(rows, seed=123, holdout_frac=0.25)
    assert len(train) == 75
    assert len(test) == 25

    # Check stratification
    for label in INTENT_LABELS:
        train_count = sum(1 for r in train if r["label"] == label)
        test_count = sum(1 for r in test if r["label"] == label)
        assert train_count == 15
        assert test_count == 5


def test_mini_pipeline_fit_predict() -> None:
    rows = generate_rows(n_per_class=15, seed=99)
    train_texts = [r["text"] for r in rows]
    train_labels = [r["label"] for r in rows]

    pipeline = build_pipeline()
    pipeline.fit(train_texts, train_labels)

    # Predict test
    test_phrase = "нужен кредит на закупку товара для магазина"
    pred = pipeline.predict([test_phrase])[0]
    assert pred in INTENT_LABELS

    proba = pipeline.predict_proba([test_phrase])[0]
    assert len(proba) == len(INTENT_LABELS)
    assert np.isclose(proba.sum(), 1.0, atol=1e-3)
