#!/usr/bin/env python3
"""Check Victor over real HTTP with an explicitly synthetic backendV1 snapshot."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def verify(base: str, *, require_qwen: bool = False) -> dict:
    parsed = urlsplit(base)
    if (
        parsed.scheme != "http"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path.rstrip("/")
        or not (
            parsed.hostname == "localhost"
            or ipaddress.ip_address(parsed.hostname or "").is_loopback
        )
    ):
        raise ValueError("verification needs an HTTP loopback origin")
    http = build_opener(ProxyHandler({}))
    rows = []

    def request(path, payload=None):
        headers = {"Content-Type": "application/json"}
        if key := os.getenv("CREDIT_AI_API_KEY"):
            headers["Authorization"] = "Bearer " + key
        envelope = (
            None
            if payload is None
            else {
                "request_id": str(uuid4()),
                "task": "chat",
                "created_at": datetime.now(UTC).isoformat(),
                "payload": payload,
            }
        )
        started = perf_counter()
        req = Request(
            base.rstrip("/") + path,
            data=None
            if envelope is None
            else json.dumps(envelope, ensure_ascii=False).encode("utf-8"),
            headers=headers,
        )
        with http.open(req, timeout=45) as response:
            data = json.load(response)
        return data, round(perf_counter() - started, 3)

    health, _ = request("/health")
    assert (
        health["chat_mode"] == "strategies" and health["assistant_name"] == "Виктор"
    ), health
    initial_loaded = health["classifier_loaded"]
    intro, _ = request("/chat/start", {"context": {}})
    assert (
        "Виктор" in intro["payload"]["content"]
        and intro["payload"]["missing_fields"] == []
    )
    snapshot = json.loads(
        (ROOT / "tests/fixtures/strategy_limits_v1.json").read_text(encoding="utf-8")
    )
    for name, text, context in [
        ("identity", "Как тебя зовут?", {}),
        ("off_topic", "Расскажи анекдот", {}),
        ("recommendation", "Помоги выбрать стратегию", {"strategy_limits": snapshot}),
        (
            "calculator",
            "Сравни мой вариант из калькулятора",
            {
                "strategy_limits": snapshot,
                "calculator": {
                    "product_slug": "express-loan",
                    "amount": 100000,
                    "term_months": 6,
                    "rate": 21.5,
                },
            },
        ),
    ]:
        reply, seconds = request(
            "/chat",
            {"messages": [{"role": "user", "content": text}], "context": context},
        )
        assert reply["status"] == "ok", reply
        data = reply["payload"]
        assert (
            data["missing_fields"] == [] and "залог" not in data["content"].lower()
        ), data
        assert data["extracted"] == {
            "amount": None,
            "term_months": None,
            "purpose": None,
        }, data
        if name == "identity":
            assert "Виктор" in data["content"], data
        if name == "off_topic":
            assert any(
                word in data["content"].lower()
                for word in ("стратег", "вернём", "вернем", "кабинет")
            ), data
        if name in {"recommendation", "calculator"}:
            strategies = data["strategies"]
            assert (
                len(strategies["products"]) == 3
                and strategies["recommended"]["product_slug"] == "investment"
            ), data
            for p in strategies["products"]:
                original = next(
                    v
                    for v in snapshot["products"]
                    if v["product_slug"] == p["product_slug"]
                )
                assert all(
                    p[k] == original[k]
                    for k in ["rate", "term_months", "limit", "monthly_payment"]
                ), data
            assert not strategies["is_credit_decision"]
        genuine = data["question_backend"].startswith("qwen")
        rows.append(
            {
                "case": name,
                "seconds": seconds,
                "genuine_qwen": genuine,
                "response": data,
            }
        )
        print(
            json.dumps(
                {
                    "case": name,
                    "seconds": seconds,
                    "genuine_qwen": genuine,
                    "error": data["question_error"],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    final, _ = request("/health")
    assert final["classifier_loaded"] == initial_loaded, (
        "Strategy chat must not load RuBERT"
    )
    passed = sum(r["genuine_qwen"] for r in rows)
    result = {
        "status": "passed"
        if not require_qwen or passed == len(rows)
        else "generation_failed",
        "transport": "actual_http",
        "financial_data": "synthetic snapshot generated by backendV1 calculate(), not live DB",
        "live_backend_handoff_verified": False,
        "genuine_qwen_turns": passed,
        "turns": rows,
        "classifier_loaded_unchanged": True,
        "health": final,
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18089")
    parser.add_argument("--require-qwen", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = verify(args.base_url, require_qwen=args.require_qwen)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(
        json.dumps(
            {k: v for k, v in report.items() if k not in {"turns", "health"}},
            ensure_ascii=False,
        )
    )
    raise SystemExit(0 if report["status"] == "passed" else 1)


if __name__ == "__main__":
    main()
