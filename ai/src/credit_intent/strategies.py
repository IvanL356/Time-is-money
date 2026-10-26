"""Validated, read-only strategy calculations from backendV1, never LLM arithmetic."""

from __future__ import annotations

import json
import math
import os
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

Strategy = Literal["balance", "profitability", "growth"]
PRODUCTS = {
    "express-loan": ("balance", "Экспресс-кредит", "Найти баланс"),
    "working-capital": ("profitability", "Оборотный кредит", "Выйти в плюс"),
    "investment": ("growth", "Инвестиционный кредит", "Нарастить выручку"),
}
DATA_FIELD = "company.strategy_limits"


class LimitCheck(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    status: Literal["passed", "failed", "not_evaluated"]
    detail: str | None = Field(default=None, max_length=500)


class StrategyProduct(BaseModel):
    model_config = ConfigDict(extra="ignore")
    product_slug: Literal["express-loan", "working-capital", "investment"]
    strategy: Strategy
    term_months: int = Field(ge=1, le=360, strict=True)
    rate: float = Field(ge=0, le=100, allow_inf_nan=False)
    min_score: float = Field(ge=0, le=100, allow_inf_nan=False)
    available: bool = Field(strict=True)
    checks: list[LimitCheck] = Field(min_length=1, max_length=32)
    monthly_payment: int | None = Field(default=None, ge=0, strict=True)
    limit: int | None = Field(default=None, ge=0, strict=True)
    displayed_load: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    # Optional future backend ranking, distinct from the customer's 0–100 score.
    score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def consistent(self):
        if self.strategy != PRODUCTS[self.product_slug][0]:
            raise ValueError("product/strategy mismatch")
        if self.available and (
            self.limit is None
            or self.monthly_payment is None
            or any(c.status == "failed" for c in self.checks)
        ):
            raise ValueError("available product has incomplete or failed calculation")
        return self

    @property
    def title(self) -> str:
        return PRODUCTS[self.product_slug][1]

    @property
    def strategy_title(self) -> str:
        return PRODUCTS[self.product_slug][2]


class StrategyLimits(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: Literal["strategy-limits-v1"]
    months: int = Field(ge=0, le=120, strict=True)
    company_strategy: Strategy | None = None
    grade: Literal["A", "B", "C", "D", "E"] | None = None
    grade_source: Literal["application", "profile"] | None = None
    score: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    products: list[StrategyProduct] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def all_three(self):
        if {p.product_slug for p in self.products} != set(PRODUCTS):
            raise ValueError("exactly three distinct strategy products required")
        for product in self.products:
            codes = [c.code for c in product.checks]
            if len(set(codes)) != len(codes) or "min_score" not in codes:
                raise ValueError("missing or duplicate backend checks")
            check = next(c for c in product.checks if c.code == "min_score")
            expected = (
                "not_evaluated"
                if self.score is None
                else ("passed" if self.score >= product.min_score else "failed")
            )
            if check.status != expected:
                raise ValueError("inconsistent backend score check")
        return self


class CalculatorChoice(BaseModel):
    """A user's hypothetical choice, never an authoritative bank offer."""

    model_config = ConfigDict(extra="forbid")
    product_slug: Literal["express-loan", "working-capital", "investment"] | None = None
    amount: int | None = Field(default=None, gt=0, strict=True)
    term_months: int | None = Field(default=None, ge=1, le=360, strict=True)
    rate: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    monthly_payment: int | None = Field(default=None, ge=0, strict=True)


def fetch_strategy_limits(company_id: str) -> dict:
    """GET the current user's computed limits using a server-only backend JWT."""
    base = os.getenv("CREDIT_BACKEND_URL", "").strip()
    token = os.getenv("CREDIT_BACKEND_TOKEN", "").strip()
    if not base or not token:
        return {"status": "not_configured", "limits": None}
    try:
        identifier = UUID(company_id)
        parsed = urlsplit(base)
        timeout = float(os.getenv("CREDIT_BACKEND_TIMEOUT_SECONDS", "3"))
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or not math.isfinite(timeout)
            or not 0 < timeout <= 10
            or "\n" in token
            or "\r" in token
        ):
            raise ValueError("invalid backend configuration")
        url = (
            base.rstrip("/")
            + f"/companies/{identifier}/recommendations/strategy-limits"
        )
        with (
            httpx.Client(
                timeout=timeout,
                trust_env=False,
                follow_redirects=False,
                headers={
                    "Accept": "application/json",
                    "Authorization": "Bearer " + token,
                },
            ) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code in {401, 403}:
                return {"status": "unauthorized", "limits": None}
            if response.status_code == 404:
                return {"status": "not_found", "limits": None}
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=8192):
                body.extend(chunk)
                if len(body) > 128_000:
                    raise ValueError("strategy response too large")
        limits = StrategyLimits.model_validate(json.loads(body))
        return {"status": "ok", "limits": limits.model_dump(mode="json")}
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, TypeError):
        return {"status": "unavailable", "limits": None}


def compare(
    limits: StrategyLimits,
    selected: str | None = None,
    calculator: CalculatorChoice | None = None,
) -> dict:
    """Highest supplied product score; honest tie-breaks for the current shared S."""
    rows = []
    for p in limits.products:
        pending = [c.code for c in p.checks if c.status == "not_evaluated"]
        ready = (
            p.available
            and bool(p.limit)
            and limits.months >= 6
            and limits.score is not None
            and not pending
            and limits.score >= p.min_score
        )
        rows.append(
            {
                **p.model_dump(mode="json"),
                "title": p.title,
                "strategy_title": p.strategy_title,
                "eligible": ready,
                "pending_checks": pending,
                "matches_company_strategy": p.strategy == limits.company_strategy,
            }
        )
    for row in rows:
        row["covers_requested_amount"] = (
            not calculator
            or calculator.amount is None
            or (row["limit"] is not None and row["limit"] >= calculator.amount)
        )
    candidates = [p for p in rows if p["eligible"] and p["covers_requested_amount"]]
    scored = [p for p in candidates if p["score"] is not None]
    partial_scores = bool(scored) and len(scored) != len(candidates)
    if partial_scores:
        ranked = []
        basis = "incomplete_product_scores"
    else:
        # Unknown displayed load is never treated as a zero load advantage.
        ranked = sorted(
            candidates,
            key=lambda p: (
                -(p["score"] if p["score"] is not None else limits.score),
                not p["matches_company_strategy"],
                p["displayed_load"] if p["displayed_load"] is not None else math.inf,
                list(PRODUCTS).index(p["product_slug"]),
            ),
        )
        basis = "product_score" if scored else "shared_customer_score"
    winner = ranked[0] if ranked else None
    chosen_slug = (
        calculator.product_slug
        if calculator and calculator.product_slug
        else next(
            (slug for slug, values in PRODUCTS.items() if values[0] == selected), None
        )
    )
    chosen = next((p for p in rows if p["product_slug"] == chosen_slug), None)
    reference = chosen or winner
    comparison = None
    if selected or calculator:
        differences = []
        if reference and calculator:
            if calculator.amount is not None and (
                reference["limit"] is None or calculator.amount > reference["limit"]
            ):
                differences.append("amount_above_limit")
            if (
                calculator.term_months is not None
                and calculator.term_months != reference["term_months"]
            ):
                differences.append("different_term")
            if calculator.rate is not None and calculator.rate != reference["rate"]:
                differences.append("different_rate")
            if (
                calculator.monthly_payment is not None
                and calculator.monthly_payment != reference["monthly_payment"]
            ):
                differences.append("different_payment")
        comparison = {
            "selected_product_slug": chosen_slug,
            "benchmark_product_slug": reference["product_slug"] if reference else None,
            "status": (
                "custom"
                if calculator and calculator.model_dump(exclude_none=True)
                else "selection_required"
            )
            if not chosen
            else (
                "unavailable"
                if not chosen["eligible"]
                else (
                    "needs_review"
                    if differences
                    else (
                        "best"
                        if winner and chosen_slug == winner["product_slug"]
                        else "alternative"
                    )
                )
            ),
            "differences": differences,
            "calculator": calculator.model_dump(mode="json", exclude_none=True)
            if calculator
            else None,
        }
    return {
        "status": "ok"
        if winner
        else (
            "incomplete_scores"
            if partial_scores
            else (
                "requested_amount_above_limits"
                if any(p["eligible"] for p in rows)
                else "no_eligible_products"
            )
        ),
        "products": rows,
        "recommended": winner,
        "ranking_basis": basis,
        "customer_score": limits.score,
        "risk_grade": limits.grade,
        "grade_source": limits.grade_source,
        "company_strategy": limits.company_strategy,
        "comparison": comparison,
        "source": "backend_strategy_limits",
        "version": limits.version,
        "is_credit_decision": False,
    }
