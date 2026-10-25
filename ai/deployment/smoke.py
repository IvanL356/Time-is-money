"""Exercise local chat and the optional SYNTHETIC catalogue fixture over real HTTP.

Run inside the ai container after starting deployment/compose.demo.yaml.
This checks AI-service contracts, not the complete banking product.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

HTTP = build_opener(ProxyHandler({}))


def read(url, payload=None):
    headers = {"Accept": "application/json"}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    key = os.getenv("CREDIT_AI_API_KEY")
    if key and "/chat" in url:
        headers["Authorization"] = "Bearer " + key
    request = Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode()
        if payload is not None
        else None,
        headers=headers,
    )
    with HTTP.open(request, timeout=45) as response:
        return json.load(response)


def envelope(payload):
    return {
        "request_id": str(uuid4()),
        "task": "chat",
        "created_at": datetime.now(UTC).isoformat(),
        "payload": payload,
    }


def main():
    assert os.getenv("CREDIT_DIALOGUE_BACKEND") == "local", (
        "smoke requires local dialogue"
    )
    assert os.getenv("CREDIT_INTENT_DEVICE") == "cpu", "smoke requires CPU inference"
    base = os.getenv("CREDIT_AI_SMOKE_URL", "http://127.0.0.1:8089")
    initial = read(base + "/health")
    assert initial["status"] == "ok" and initial["backend"] == "transformer"
    assert initial["classifier_loaded"] is False, "run on a fresh AI process"
    intro = read(base + "/chat/start", envelope({"context": {}}))
    assert intro["status"] == "ok" and intro["payload"]["content"].strip()
    messages = [
        {"role": "assistant", "content": intro["payload"]["content"]},
        {"role": "user", "content": "Нужен кредит на закупку товара"},
    ]
    partial = read(base + "/chat", envelope({"messages": messages, "context": {}}))
    assert partial["status"] == "ok" and partial["payload"]["stage"] == "collecting"
    assert read(base + "/health")["classifier_loaded"] is False
    messages.append({"role": "assistant", "content": partial["payload"]["content"]})
    messages.append(
        {
            "role": "user",
            "content": "Нужно 1.5 млн на 12 месяцев. ООО, розничная торговля, бизнесу 3 года, годовая выручка 24 млн рублей, без залога.",
        }
    )
    full = read(base + "/chat", envelope({"messages": messages, "context": {}}))
    assert full["status"] == "ok" and full["payload"]["stage"] == "ready", full
    assert full["payload"]["extracted"]["amount"] == 1500000
    assert full["payload"]["extracted"]["term_months"] == 12
    assert read(base + "/health")["classifier_loaded"] is True
    catalog_url = os.environ["CREDIT_CATALOG_URL"].rstrip("/")
    products = read(
        catalog_url + "/credits/products?purpose=working_capital&amount=1500000"
    )
    assert products and all("Учебный" in item["name"] for item in products)
    assert all(item["min_amount"] <= 1500000 <= item["max_amount"] for item in products)
    print(
        "LOCAL AI DEPLOYMENT SMOKE PASSED: start/partial/ready, real CPU classifier, synthetic GET catalogue"
    )


if __name__ == "__main__":
    main()
