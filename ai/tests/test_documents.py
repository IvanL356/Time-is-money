from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.app import create_app, get_classifier  # noqa: E402
from credit_intent.documents import checklist, classify_document  # noqa: E402

MODEL = ROOT / "models" / "intent_classifier.joblib"


def test_document_types_and_unknown() -> None:
    assert classify_document("Выписка по счёту, остаток и обороты")["document_type"] == "statement"
    assert classify_document("Налоговая декларация УСН, КНД")["document_type"] == "declaration"
    assert classify_document("Договор поставки, стороны и предмет договора")["document_type"] == "contract"
    assert classify_document("фото витрины магазина")["document_type"] == "other"


def test_sensitive_values_never_leave_classifier() -> None:
    result = classify_document("Выписка ИНН 7707083893 паспорт 4510 123456 счёт 40817810099910004312")
    assert result["sensitive_redacted"] is True
    dumped = str(result)
    assert "7707083893" not in dumped
    assert "4510" not in dumped
    assert "40817810099910004312" not in dumped


def test_checklist_says_what_is_missing() -> None:
    state = checklist("investment", ["statement"])
    assert state["missing"] == ["declaration", "contract"]
    assert state["ready_to_submit"] is False
    ready = checklist("overdraft", ["statement"])
    assert ready["ready_to_submit"] is True


def test_api_classify_returns_checklist_without_source_text() -> None:
    if not MODEL.exists():
        pytest.skip("model not trained")
    get_classifier.cache_clear()
    client = TestClient(create_app(MODEL))
    secret = "декларация УСН ИНН 7707083893"
    res = client.post("/documents/classify", json={"text": secret, "intent": "working_capital"})
    assert res.status_code == 200
    body = res.json()
    assert body["document_type"] == "declaration"
    assert body["checklist"]["missing"] == ["statement"]
    assert secret not in res.text
    assert "7707083893" not in res.text
