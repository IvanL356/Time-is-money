from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.app import create_app, get_classifier  # noqa: E402
from credit_intent.labels import INTENT_LABELS  # noqa: E402

MODEL = ROOT / "models" / "intent_classifier.joblib"


@pytest.fixture(scope="module")
def client() -> TestClient:
    if not MODEL.exists():
        pytest.skip("Model not found")
    get_classifier.cache_clear()
    return TestClient(create_app(MODEL))


def test_api_health_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["backend"] == "linearsvc"
    assert set(data["labels"]) == set(INTENT_LABELS)


def test_api_predict_all_classes(client: TestClient) -> None:
    samples = [
        ("нужны деньги на закупку товара 1 млн, оборотный кредит", "working_capital"),
        ("хотим купить станок и сделать ремонт цеха", "investment"),
        ("подключите овердрафт к расчетному счету на пару дней", "overdraft"),
        ("перекредитовать действующий долг в другом банке", "refinance"),
        ("какие варианты кредитования есть для начинающего ип", "consultation"),
    ]
    for text, expected in samples:
        res = client.post("/predict", json={"text": text, "consult": False})
        assert res.status_code == 200
        data = res.json()
        assert data["intent"] == expected
        assert 0.0 <= data["confidence"] <= 1.0
        assert "slots" in data
        assert "missing_slots" in data


def test_api_predict_validation(client: TestClient) -> None:
    # Empty string
    res = client.post("/predict", json={"text": ""})
    assert res.status_code == 422

    # Whitespace only
    res2 = client.post("/predict", json={"text": "     \n\t   "})
    assert res2.status_code == 422


def test_api_documents_classify_and_checklist(client: TestClient) -> None:
    doc_text = "Выписка по расчетному счету ООО Ромашка за последние 6 месяцев"
    res = client.post(
        "/documents/classify",
        json={
            "text": doc_text,
            "intent": "working_capital",
            "already_uploaded": ["declaration"],
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["document_type"] == "statement"
    assert data["checklist"] is not None
    assert "statement" in data["checklist"]["present"]
    assert "declaration" in data["checklist"]["present"]
    assert data["checklist"]["ready_to_submit"] is True


def test_api_documents_classify_invalid_intent(client: TestClient) -> None:
    res = client.post(
        "/documents/classify",
        json={
            "text": "какой-то документ",
            "intent": "unknown_intent_name",
        },
    )
    assert res.status_code == 422
