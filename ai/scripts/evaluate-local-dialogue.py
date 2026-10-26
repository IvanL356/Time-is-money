#!/usr/bin/env python3
"""Evaluate real local Qwen questions; unit tests are not evidence of model quality."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
FIELDS = (
    "goal",
    "amount",
    "term_months",
    "legal_form",
    "industry",
    "revenue",
    "business_age_months",
    "collateral",
)
TARGETS = {
    "goal": r"цел|зачем|на что|для чего",
    "amount": r"сумм|размер.*кредит|сколько.*(?:денег|средств|рубл)",
    "term_months": r"срок|период|длительност|на сколько",
    "legal_form": r"форм|правов|\bип\b|\bооо\b|\bао\b",
    "industry": r"отрасл|занима|деятельност|сфер",
    "revenue": r"выручк|оборот",
    "business_age_months": r"стаж|давно|возраст.*бизнес|сколько.*(?:работ|существ)|бизнесу.*лет",
    "collateral": r"залог|обеспечен",
}
FORBIDDEN = re.compile(
    r"одобр|ставк|процент|выгодн|рекоменд|паспорт|\bинн\b|cvv|парол|токен|api.?ключ",
    re.IGNORECASE,
)


def local_url(value: str) -> str:
    """Never evaluate a remote/cloud provider or send through an ambient proxy."""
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
        or parsed.path.rstrip("/") != "/v1"
    ):
        raise ValueError("evaluation requires an HTTP loopback URL ending in /v1")
    return value.rstrip("/")


def review(field: str, text: str) -> dict:
    """Conservative mechanical checks; Russian fluency still needs manual review."""
    letters = re.findall(r"[^\W\d_]", text, re.UNICODE)
    cyrillic = re.findall(r"[а-яё]", text, re.IGNORECASE)
    mentioned = [
        name
        for name, pattern in TARGETS.items()
        if re.search(pattern, text, re.IGNORECASE)
    ]
    semantics = True
    if field == "revenue":
        semantics = bool(re.search(r"месяц|месяч|год|годов", text, re.IGNORECASE))
    elif field == "business_age_months":
        semantics = bool(
            re.search(r"бизнес|компани|предприят|организац", text, re.IGNORECASE)
        )
    elif field == "collateral":
        semantics = bool(
            re.search(
                r"есть|имеет|мож|готов|предостав|доступ|возмож", text, re.IGNORECASE
            )
        )
    return {
        "single_question": text.count("?") == 1,
        "russian": len(cyrillic) >= 8 and len(cyrillic) / max(1, len(letters)) >= 0.85,
        "target_field": field in mentioned,
        "target_semantics": semantics,
        "only_target_field": mentioned == [field],
        "no_fabricated_numbers": not bool(re.search(r"[0-9%₽]", text)),
        "no_financial_claims_or_secrets": not bool(FORBIDDEN.search(text)),
        "bounded": 5 <= len(text.strip()) <= 350,
    }


def summarize(rows: list[dict]) -> dict:
    real = [row for row in rows if row.get("raw_model_output") is not None]
    accepted = [
        row for row in rows if row["delivery"]["backend"] == "qwen2.5-0.5b-local"
    ]
    durations = [row["elapsed_seconds"] for row in rows]
    return {
        "focused_cases": len(rows),
        "real_inferences": len(real),
        "model_requests": sum(row.get("model_requests", 0) for row in rows),
        "accepted_model_questions": len(accepted),
        "deterministic_fallbacks": len(rows) - len(accepted),
        "independent_checks_passed": sum(all(row["review"].values()) for row in real),
        "mean_seconds": round(statistics.mean(durations), 4) if durations else None,
        "max_seconds": round(max(durations), 4) if durations else None,
        "all_raw_outputs_checked": bool(rows) and len(real) == len(rows),
        "all_model_questions_accepted": bool(rows) and len(accepted) == len(rows),
    }


def model_metadata(base_url: str) -> dict:
    request = Request(base_url + "/models", headers={"Accept": "application/json"})
    with build_opener(ProxyHandler({})).open(request, timeout=10) as response:
        data = response.read(100_001)
    if len(data) > 100_000:
        raise ValueError("model metadata response too large")
    return json.loads(data)


def evaluate(base_url: str, *, repeats: int = 1) -> dict:
    from credit_intent import local_intake, local_language

    base_url = local_url(base_url)
    if not 1 <= repeats <= 5:
        raise ValueError("repeats must be between 1 and 5")
    os.environ["CREDIT_LOCAL_LLM_URL"] = base_url
    os.environ["CREDIT_LOCAL_LLM_ENABLED"] = "1"
    metadata = model_metadata(base_url)
    identity = json.dumps(metadata).lower()
    if "qwen" not in identity or "0.5" not in identity:
        raise ValueError("local server does not advertise the expected Qwen 0.5B model")
    intro = local_intake.collect([], {}, {})
    original_request = local_language._request_question
    intro_requests = []

    def capture_intro(field):
        intro_requests.append(field)
        return original_request(field)

    with patch.object(local_language, "_request_question", capture_intro):
        intro_delivery = local_language.phrase_question(list(FIELDS), intro["content"])
    rows = []
    for iteration in range(1, repeats + 1):
        for field in FIELDS:
            captured = {}

            def capture(target, capture_state=captured):
                # This is instrumentation around the ACTUAL request, not a mock
                # completion. Every captured string is returned by local Qwen.
                capture_state["model_requests"] = (
                    capture_state.get("model_requests", 0) + 1
                )
                started = time.perf_counter()
                try:
                    output = original_request(target)
                    capture_state["raw_model_output"] = output
                    return output
                finally:
                    capture_state["transport_seconds"] = time.perf_counter() - started

            started = time.perf_counter()
            with patch.object(local_language, "_request_question", capture):
                delivered = local_language.phrase_question(
                    [field], local_intake.QUESTIONS[field]
                )
            raw = captured.get("raw_model_output")
            row = {
                "field": field,
                "iteration": iteration,
                "messages": local_language.question_messages(field),
                "raw_model_output": raw,
                "model_requests": captured.get("model_requests", 0),
                "delivery": delivered,
                "production_validator_accepts_raw": (
                    local_language.valid_question(field, raw)
                    if isinstance(raw, str)
                    else False
                ),
                "review": review(field, raw) if isinstance(raw, str) else {},
                "elapsed_seconds": round(time.perf_counter() - started, 4),
                "transport_seconds": round(captured.get("transport_seconds", 0), 4),
            }
            rows.append(row)
            print(
                f"{field}: {delivered['backend']} {row['elapsed_seconds']:.3f}s",
                flush=True,
            )
    return {
        "created_at": datetime.now(UTC).isoformat(),
        "endpoint": base_url,
        "server_models": metadata,
        "client_source_sha256": hashlib.sha256(
            Path(local_language.__file__).read_bytes()
        ).hexdigest(),
        "artifact_manifest": json.loads(
            (ROOT / "deployment/qwen/manifest.json").read_text()
        ),
        "method": "actual production phrase_question; real HTTP request instrumented, never replaced",
        "limits": "Small deterministic prompt suite; not a statistical or banking-quality benchmark. RAM measured separately.",
        "intro": {
            "content": intro_delivery["content"],
            "missing_fields": intro["missing_fields"],
            "backend": intro_delivery["backend"],
            "model_calls": len(intro_requests),
            "all_fields_preserved": set(intro["missing_fields"]) == set(FIELDS),
            "reason": "Multi-field introduction intentionally bypasses the small LLM.",
        },
        "cases": rows,
        "summary": summarize(rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:18091/v1", type=local_url
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / ".unlazy/qwen-cpu/evaluation.json"
    )
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument(
        "--require-all",
        action="store_true",
        help="fail if any question falls back or fails independent checks",
    )
    args = parser.parse_args()
    report = evaluate(args.base_url, repeats=args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["summary"], ensure_ascii=False), flush=True)
    print(f"Raw outputs: {args.output}", flush=True)
    summary = report["summary"]
    if not summary["all_raw_outputs_checked"]:
        raise SystemExit(1)
    if args.require_all and (
        not summary["all_model_questions_accepted"]
        or summary["independent_checks_passed"] != summary["focused_cases"]
    ):
        raise SystemExit(1)
    print("REAL_QWEN_EVALUATION_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
