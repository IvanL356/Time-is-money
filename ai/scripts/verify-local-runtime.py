"""Check a fresh local AI over HTTP: lazy real inference, catalog and replay."""

import argparse
import json
import time
from datetime import UTC, datetime
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


def verify(base: str, *, require_qwen: bool = False) -> dict:
    http = build_opener(ProxyHandler({}))
    timings = {}

    def read(path, payload=None):
        data = (
            None
            if payload is None
            else json.dumps(payload, ensure_ascii=False).encode()
        )
        request = Request(
            base.rstrip("/") + path,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        started = time.monotonic()
        with http.open(request, timeout=45) as response:
            result = json.load(response)
        timings[path] = round(time.monotonic() - started, 3)
        return result

    def envelope(payload):
        return {
            "request_id": str(uuid4()),
            "task": "chat",
            "created_at": datetime.now(UTC).isoformat(),
            "payload": payload,
        }

    initial = read("/health")
    assert (
        initial["backend"] == "transformer" and initial["dialogue_backend"] == "local"
    ), initial
    assert initial["classifier_loaded"] is False, "Run against a fresh AI process"
    if require_qwen:
        assert initial.get("question_model") == "qwen2.5-1.5b-instruct-q4_k_m", initial
    intro = read("/chat/start", envelope({"context": {}}))
    assert intro["status"] == "ok" and intro["payload"]["content"].strip(), intro
    history = [
        {"role": "assistant", "content": intro["payload"]["content"]},
        {"role": "user", "content": "Нужен кредит на закупку товара"},
    ]
    partial = read("/chat", envelope({"messages": history, "context": {}}))
    assert partial["status"] == "ok" and partial["payload"]["stage"] == "collecting", (
        partial
    )
    if initial.get("question_model"):
        assert partial["payload"]["question_backend"] == "qwen2.5-1.5b-local", partial
    question_seconds = timings["/chat"]
    assert read("/health")["classifier_loaded"] is False
    history.extend(
        [
            {"role": "assistant", "content": partial["payload"]["content"]},
            {
                "role": "user",
                "content": "Нужен 1 млн рублей на 12 месяцев. ИП, торговля, бизнесу 3 года, годовая выручка 20 млн рублей, без залога.",
            },
        ]
    )
    complete_request = envelope({"messages": history, "context": {}})
    complete = read("/chat", complete_request)
    cold_seconds = timings["/chat"]
    assert complete["status"] == "ok", complete
    reply = complete["payload"]
    assert reply["stage"] == "ready" and reply["assistant_backend"] == "local", reply
    assert reply["extracted"] == {
        "amount": 1000000,
        "term_months": 12,
        "purpose": "working_capital",
    }, reply
    assert reply["catalog"]["status"] == "ok" and reply["catalog"]["products"], reply
    assert read("/health")["classifier_loaded"] is True
    assert read("/chat", complete_request) == complete, (
        "same request_id must replay the completed response"
    )
    return {
        "status": "passed",
        "fresh_classifier": initial["classifier_loaded"],
        "partial_classifier": False,
        "ready_classifier": True,
        "question_backend": partial["payload"].get("question_backend"),
        "question_content": partial["payload"]["content"],
        "question_seconds": question_seconds,
        "cold_complete_seconds": cold_seconds,
        "replay_seconds": timings["/chat"],
        "reply": reply,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18089")
    parser.add_argument("--require-qwen", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            verify(args.base_url, require_qwen=args.require_qwen),
            ensure_ascii=False,
            indent=2,
        )
    )
