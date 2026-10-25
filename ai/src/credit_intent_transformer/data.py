"""Read explicit local training/development splits without sibling fallbacks."""

from pathlib import Path

import pandas as pd

from .labels import INTENT_LABELS

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCAL_DATA = REPO_ROOT / "data/neural"


def data_dir():
    return LOCAL_DATA


def load_split(name: str, directory: Path | None = None):
    path = (directory or LOCAL_DATA) / name
    frame = pd.read_csv(path)
    if not {"text", "label"} <= set(frame.columns):
        raise ValueError(f"{path}: text and label columns required")
    if frame[["text", "label"]].isna().any().any():
        raise ValueError(f"{path}: null texts or labels")
    if not frame.text.map(
        lambda value: isinstance(value, str) and bool(value.strip())
    ).all():
        raise ValueError(f"{path}: empty text")
    unknown = set(frame.label) - set(INTENT_LABELS)
    missing = set(INTENT_LABELS) - set(frame.label)
    if unknown or missing:
        raise ValueError(f"{path}: unknown labels {unknown}; missing labels {missing}")
    return frame
