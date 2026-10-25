from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from credit_intent.app import create_app, get_classifier
from credit_intent.labels import INTENT_LABELS

MODEL = ROOT / "models" / "intent_classifier.joblib"


@pytest.fixture
def client() -> TestClient:
    if not MODEL.exists():
        pytest.skip("model not trained yet")
    get_classifier.cache_clear()
    return TestClient(create_app(MODEL))


def test_health(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["backend"] == "linearsvc"
    assert set(body["labels"]) >= set(INTENT_LABELS)


def test_predict_request_response(client: TestClient) -> None:
    res = client.post(
        "/predict",
        json={"text": "нужен 1.5 млн на закупку товара к сезону", "consult": False},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "working_capital"
    assert 0.0 <= body["confidence"] <= 1.0
    assert body["product_hint"]
    assert set(body["scores"]) == set(INTENT_LABELS)


def test_empty_text_rejected(client: TestClient) -> None:
    res = client.post("/predict", json={"text": "   "})
    assert res.status_code == 422


def test_index_page(client: TestClient) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "Отправить" in res.text
    assert 'fetch("/chat"' in res.text
