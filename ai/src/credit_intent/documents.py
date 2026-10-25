"""Classify a document excerpt locally and say what the application still needs.

No OCR, no external LLM, no raw text in the response. Sensitive numbers are
redacted before classification and never returned.
"""

from __future__ import annotations

import re
from pathlib import Path

from .labels import INTENT_LABELS

DOC_LABELS = ("statement", "declaration", "contract", "other")
REQUIRED = {
    "working_capital": ("statement", "declaration"),
    "investment": ("statement", "declaration", "contract"),
    "overdraft": ("statement",),
    "refinance": ("statement", "contract"),
    "consultation": (),
}
TITLES = {
    "statement": "выписка по счёту",
    "declaration": "налоговая декларация",
    "contract": "договор",
}
RULES = (
    ("statement", ("выписк", "остаток", "оборот по счету", "оборот по счёту", "движение средств")),
    ("declaration", ("декларац", "усн", "ндс", "налоговая база", "кнд")),
    ("contract", ("договор", "стороны", "поставк", "аренды", "предмет договора")),
)
SENSITIVE = (
    re.compile(r"\b\d{10}\b|\b\d{12}\b"),  # ИНН
    re.compile(r"\b\d{4}\s?\d{6}\b"),  # паспорт
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),  # счёт / карта
    re.compile(r"(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}"),
)
MAX_CHARS = 20_000
MAX_BYTES = 1_000_000


def classify_document(text: str) -> dict:
    redacted, sensitive_found = redact(text or "")
    label, confidence = _label(redacted.lower().replace("ё", "е"))
    return {
        "document_type": label,
        "confidence": confidence,
        "sensitive_redacted": sensitive_found,
        "excerpt_chars": min(len(redacted), MAX_CHARS),
    }


def checklist(intent: str, uploaded: list[str]) -> dict:
    if intent not in INTENT_LABELS:
        raise ValueError(f"unknown intent: {intent}")
    present = [item for item in DOC_LABELS if item in uploaded and item != "other"]
    required = list(REQUIRED[intent])
    missing = [item for item in required if item not in present]
    return {
        "intent": intent,
        "required": required,
        "present": present,
        "missing": missing,
        "ready_to_submit": not missing,
        "missing_titles": [TITLES[item] for item in missing],
    }


def read_text_file(path: Path) -> str:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise ValueError("file does not exist")
    if resolved.stat().st_size > MAX_BYTES:
        raise ValueError("file is larger than 1 MB")
    if resolved.suffix.lower() not in {".txt", ".md", ".csv"}:
        raise ValueError("only txt, md, and csv excerpts are accepted")
    return resolved.read_text(encoding="utf-8", errors="replace")[:MAX_CHARS]


def redact(text: str) -> tuple[str, bool]:
    found = False
    redacted = text
    for pattern in SENSITIVE:
        redacted, count = pattern.subn("[скрыто]", redacted)
        found = found or count > 0
    return redacted[:MAX_CHARS], found


def _label(text: str) -> tuple[str, float]:
    scores = {label: 0 for label in DOC_LABELS if label != "other"}
    for label, needles in RULES:
        scores[label] = sum(1 for needle in needles if needle in text)
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return "other", 0.5
    confidence = min(0.99, 0.6 + 0.15 * scores[best])
    return best, confidence
