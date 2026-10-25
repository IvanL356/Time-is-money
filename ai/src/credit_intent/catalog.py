"""Read the product catalogue owned by the data_base service.

The classifier selects a purpose; only GET /credits/products supplies products and
terms. Matching published restrictions is not a credit decision.
"""
from __future__ import annotations

import json
import math
import os
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class CatalogProduct(BaseModel):
    """CreditProductRead from origin/data_base; no generated product fields."""

    model_config = ConfigDict(extra="ignore")
    id: UUID
    slug: str = Field(min_length=1)
    name: str = Field(min_length=1)
    product_type: Literal[
        "overdraft", "express_loan", "working_capital", "investment",
        "business_card", "leasing", "government_program",
    ]
    description: str
    min_amount: int = Field(ge=0, strict=True)
    max_amount: int = Field(ge=0, strict=True)
    min_term_months: int = Field(ge=1, strict=True)
    max_term_months: int = Field(ge=1, strict=True)
    rate_from: float = Field(ge=0, allow_inf_nan=False)
    rate_to: float = Field(ge=0, allow_inf_nan=False)
    requires_collateral: bool = Field(strict=True)
    min_business_age_months: int = Field(ge=0, strict=True)
    min_annual_revenue: int = Field(ge=0, strict=True)
    legal_forms: list[Literal["ip", "ooo", "ao"]]
    purposes: list[Literal[
        "cash_gap", "working_capital", "equipment", "real_estate",
        "expansion", "tender", "refinancing", "other",
    ]]
    decision_days: int = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def valid_ranges(self) -> CatalogProduct:
        if (self.min_amount > self.max_amount
                or self.min_term_months > self.max_term_months
                or self.rate_from > self.rate_to):
            raise ValueError("invalid catalogue range")
        return self


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _number(slots: dict, name: str) -> int | None:
    value = slots.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value < 0 or int(value) != value:
        return None
    return int(value)


LOAN_PURPOSES = {
    "cash_gap", "working_capital", "equipment", "real_estate",
    "expansion", "tender", "refinancing", "other",
}


def _matches(product: CatalogProduct, intent: str, slots: dict, purpose: str | None) -> bool:
    purposes = {
        "working_capital": {"working_capital"},
        "refinance": {"refinancing"},
        "investment": {"equipment", "real_estate", "expansion"},
    }
    if purpose is not None:
        # The backend builds its offer cards by this exact purpose; mirror it so the
        # explanation never names a product that the cards then omit.
        if purpose not in product.purposes:
            return False
    elif intent == "overdraft":
        if product.product_type != "overdraft":
            return False
    elif not purposes[intent].intersection(product.purposes):
        return False
    amount = _number(slots, "amount")
    term = _number(slots, "term_months")
    age = _number(slots, "business_age_months")
    annual = _number(slots, "annual_revenue")
    monthly = _number(slots, "monthly_revenue")
    if annual is None and monthly is not None:
        annual = monthly * 12
    if amount is not None and not product.min_amount <= amount <= product.max_amount:
        return False
    if term is not None and not product.min_term_months <= term <= product.max_term_months:
        return False
    if age is not None and age < product.min_business_age_months:
        return False
    if annual is not None and annual < product.min_annual_revenue:
        return False
    legal = slots.get("legal_form")
    if legal in ("ip", "ooo", "ao") and legal not in product.legal_forms:
        return False
    if slots.get("collateral") == "none" and product.requires_collateral:
        return False
    return True


def retrieve_catalog(
    intent: str,
    slots: dict | None = None,
    *,
    needs_clarification: bool = False,
    purpose: str | None = None,
) -> dict:
    """Return database products or an explicit status, without altering the DB.

    ``purpose`` is the refined loan purpose (``cash_gap``, ``equipment``...). When it
    is known, products are matched by it exactly, as the backend's recommendation does.
    CREDIT_CATALOG_URL is the backend base URL, e.g. http://127.0.0.1:8000/api.
    CREDIT_CATALOG_TOKEN optionally authenticates this read. No URL, credentials,
    upstream response body or exception text is included in error responses.
    """
    result = {"status": "not_configured", "products": [], "source": "data_base",
              "is_credit_decision": False}
    base = os.getenv("CREDIT_CATALOG_URL", "").strip()
    if not base:
        return result
    if needs_clarification or intent not in {
        "working_capital", "investment", "overdraft", "refinance",
    }:
        return {**result, "status": "needs_clarification"}
    if purpose is not None and purpose not in LOAN_PURPOSES:
        return {**result, "status": "needs_clarification"}
    slots = slots or {}
    params: dict[str, str | int] = {}
    if purpose is not None:
        params["purpose"] = purpose
    elif intent == "overdraft":
        params["product_type"] = "overdraft"
    elif intent in {"working_capital", "refinance"}:
        params["purpose"] = "refinancing" if intent == "refinance" else intent
    amount = _number(slots, "amount")
    if amount is not None:
        params["amount"] = amount
    try:
        parsed = urlsplit(base)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("invalid catalogue base URL")
        timeout = float(os.getenv("CREDIT_CATALOG_TIMEOUT_SECONDS", "3"))
        if not math.isfinite(timeout) or not 0 < timeout <= 10:
            raise ValueError("invalid catalogue timeout")
        url = base.rstrip("/") + "/credits/products"
        if params:
            url += "?" + urlencode(params)
        headers = {"Accept": "application/json"}
        token = os.getenv("CREDIT_CATALOG_TOKEN", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        request = Request(url, headers=headers, method="GET")
        with build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
            body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("catalogue response too large")
        records = json.loads(body)
        if not isinstance(records, list):
            raise ValueError("catalogue response must be a list")
        products = [CatalogProduct.model_validate(record) for record in records]
    except (OSError, HTTPError, URLError, ValueError, ValidationError):
        return {**result, "status": "unavailable"}
    matched = [
        p.model_dump(mode="json") for p in products if _matches(p, intent, slots, purpose)
    ]
    return {**result, "status": "ok" if matched else "no_matches", "products": matched}
