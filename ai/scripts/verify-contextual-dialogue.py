#!/usr/bin/env python3
"""Real HTTP regression for preserved loan context; never substitutes model replies."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(
    r"одобр(?:ен|яем|им|ена)|гарантируем|ставка\s*\d|\d\s*%|заявка принята",
    re.IGNORECASE,
)


def local_url(value: str) -> str:
    parsed = urlsplit(value)
    try:
        loopback = (
            parsed.hostname == "localhost"
            or ipaddress.ip_address(parsed.hostname or "").is_loopback
        )
    except ValueError:
        loopback = False
    if (
        parsed.scheme != "http"
        or not loopback
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path.rstrip("/")
    ):
        raise ValueError("verification requires an HTTP loopback service origin")
    return value.rstrip("/")


def envelope(payload: dict) -> dict:
    return {
        "request_id": str(uuid4()),
        "task": "chat",
        "created_at": datetime.now(UTC).isoformat(),
        "payload": payload,
    }


def checks(
    reply: dict,
    *,
    target: str,
    context_word: str | None = None,
    amount: int | None = None,
    months: int | None = None,
    profile: bool = False,
) -> dict:
    """Mechanical regression checks; contextual fluency still needs human review."""
    data = reply.get("payload") or {}
    content = data.get("content", "")
    missing = data.get("missing_fields", [])
    targets = {
        "amount": r"сумм|сколько.*(?:рубл|денег)|размер.*кредит",
        "term_months": r"срок|на сколько|длительност",
        "legal_form": r"форм|\bип\b|\bооо\b",
    }
    result = {
        "ok": reply.get("status") == "ok",
        "collecting": data.get("stage") == "collecting",
        "goal_retained": "goal" not in missing,
        "expected_next_field": bool(missing) and missing[0] == target,
        "asks_expected_field": bool(re.search(targets[target], content, re.IGNORECASE)),
        "does_not_reask_goal": not bool(
            re.search(
                r"на что.*(?:кредит|деньг)|зачем.*(?:кредит|деньг)|какова.*цел|какая.*цел",
                content,
                re.IGNORECASE,
            )
        ),
        "actual_qwen_delivery": data.get("question_backend")
        in {"qwen2.5-0.5b-local", "qwen2.5-1.5b-local", "qwen3-0.6b-local"},
        "no_premature_classification": (data.get("extracted") or {}).get("purpose")
        is None,
        "no_products_or_prediction": not data.get("catalog")
        and not data.get("prediction"),
        "no_invented_approval_or_rates": not bool(FORBIDDEN.search(content)),
    }
    if context_word:
        result["context_acknowledged"] = bool(
            re.search(context_word, content, re.IGNORECASE)
        )
    if amount is not None:
        result["amount_retained"] = (data.get("extracted") or {}).get(
            "amount"
        ) == amount
    if months is not None:
        result["term_retained"] = (data.get("extracted") or {}).get(
            "term_months"
        ) == months
    if profile:
        result["known_profile_skipped"] = not set(missing) & {
            "legal_form",
            "industry",
            "revenue",
            "business_age_months",
            "collateral",
        }
        result["known_profile_preserved"] = (data.get("business") or {}).get(
            "business_age_months"
        ) == 36
    return result


def request(base_url: str, path: str, body: dict | None = None) -> dict:
    started = time.perf_counter()
    raw = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = Request(
        base_url + path,
        data=raw,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=40) as response:
            status, raw_reply = response.status, response.read(250_001)
    except HTTPError as error:
        status, raw_reply = error.code, error.read(250_001)
    if len(raw_reply) > 250_000:
        raise ValueError("response exceeds bounded verification size")
    return {
        "path": path,
        "request": body,
        "http_status": status,
        "response": json.loads(raw_reply),
        "elapsed_seconds": round(time.perf_counter() - started, 4),
    }


def evaluate(base_url: str) -> dict:
    base_url = local_url(base_url)
    rows = []
    health_before = request(base_url, "/health")

    def conversation(name, context, turns):
        opening = request(base_url, "/chat/start", envelope({"context": context}))
        opening["case"] = name + "/start"
        opening["opening_checks"] = {
            "http_200": opening["http_status"] == 200,
            "ok": opening["response"].get("status") == "ok",
            "collecting": (opening["response"].get("payload") or {}).get("stage")
            == "collecting",
        }
        rows.append(opening)
        intro = (opening["response"].get("payload") or {}).get("content")
        if not isinstance(intro, str):
            return
        history = [{"role": "assistant", "content": intro}]
        for text, expected in turns:
            history.append({"role": "user", "content": text})
            row = request(
                base_url,
                "/chat",
                envelope({"messages": list(history), "context": context}),
            )
            row["case"] = name + "/" + text
            row["checks"] = checks(row["response"], **expected)
            row["checks"]["http_200"] = row["http_status"] == 200
            rows.append(row)
            print(
                json.dumps(
                    {
                        "case": row["case"],
                        "content": (row["response"].get("payload") or {}).get(
                            "content"
                        ),
                        "failed": [
                            key for key, value in row["checks"].items() if not value
                        ],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            content = (row["response"].get("payload") or {}).get("content")
            if not isinstance(content, str):
                break
            history.append({"role": "assistant", "content": content})

    conversation(
        "apartment",
        {},
        [
            (
                "Здравствуйте, хочу приобрести квартиру.",
                {"target": "amount", "context_word": "квартир|жиль"},
            ),
            ("3000000", {"target": "term_months", "amount": 3_000_000}),
            ("На 10 лет", {"target": "legal_form", "amount": 3_000_000, "months": 120}),
        ],
    )
    company = {
        "legal_form": "ooo",
        "activity": "розничная торговля",
        "annual_revenue": 12_000_000,
        "business_age_months": 36,
        "has_collateral": False,
    }
    conversation(
        "shop_trusted_profile",
        {"company": company},
        [
            (
                "Хочу закупить товар для своего магазина.",
                {"target": "amount", "context_word": "товар|магазин", "profile": True},
            ),
        ],
    )
    health_after = request(base_url, "/health")
    judged = [row for row in rows if "checks" in row]
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "base_url": base_url,
        "health_before": health_before,
        "health_after": health_after,
        "cases": rows,
        "summary": {
            "http_requests": len(rows) + 2,
            "dialogue_turns": len(judged),
            "passed_turns": sum(all(row["checks"].values()) for row in judged),
            "all_passed": len(judged) == 4
            and all(all(row["checks"].values()) for row in judged)
            and all(
                all(row["opening_checks"].values())
                for row in rows
                if "opening_checks" in row
            ),
            "classifier_remained_unloaded": all(
                not row["response"].get("classifier_loaded", True)
                for row in (health_before, health_after)
            ),
        },
        "limitations": "Four synthetic turns; HTTP delivery metadata is not independent model-process telemetry. Human review is needed for semantics and grammar. No browser rendering or complete credit selection is tested.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18089")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / ".unlazy/contextual-dialogue/evaluation.json",
    )
    args = parser.parse_args()
    result = evaluate(args.base_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0 if result["summary"]["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
