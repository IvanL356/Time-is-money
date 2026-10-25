"""Authenticated, read-only company context from the team's backend.

The backend token is a server configuration secret. Caller-supplied URLs or
credentials are never accepted. Missing age/rating stays unknown; ``created_at``
is the date of a database record, not a business registration date.
"""

from __future__ import annotations

import json
import math
import os
from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

_MAX_BYTES = 100_000


class _FinanceMonth(BaseModel):
    model_config = ConfigDict(extra="ignore")
    month: date
    revenue: int = Field(ge=0, strict=True)
    profit: int = Field(strict=True)
    pmkm: float | None = Field(default=None, allow_inf_nan=False)


class _Company(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    name: str = Field(min_length=1, max_length=255)
    legal_form: Literal["ip", "ooo", "ao"]
    activity: str | None = Field(default=None, max_length=255)
    industry: str | None = Field(default=None, max_length=255)
    annual_revenue: int | None = Field(default=None, ge=0, strict=True)
    business_age_months: int | None = Field(default=None, ge=0, strict=True)
    credit_rating: Literal["A", "B", "C", "D"] | None = None
    has_collateral: bool | None = Field(default=None, strict=True)
    business_size: Literal["micro", "small", "medium", "large"] | None = None
    finances: list[_FinanceMonth] | None = Field(default=None, max_length=6)
    recommended_strategy: Literal["profitability", "growth", "balance"] | None = None


class _Finances(BaseModel):
    model_config = ConfigDict(extra="ignore")
    company_id: UUID
    months: list[_FinanceMonth] = Field(max_length=6)
    pmkm: float | None = Field(default=None, allow_inf_nan=False)
    recommended_strategy: Literal["profitability", "growth", "balance"] | None = None


class _Unauthorized(Exception):
    pass


class _NotFound(Exception):
    pass


def _read(client: httpx.Client, url: str, *, optional: bool = False) -> dict | None:
    with client.stream("GET", url) as response:
        if response.status_code in {401, 403}:
            raise _Unauthorized
        if response.status_code == 404:
            if optional:
                return None
            raise _NotFound
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes(chunk_size=16_384):
            body.extend(chunk)
            if len(body) > _MAX_BYTES:
                raise ValueError("profile response too large")
    value = json.loads(body)
    if not isinstance(value, dict):
        raise TypeError("profile response must be an object")
    return value


def fetch_profile(company_id: str) -> dict:
    """Fetch a whitelisted company and finances, with explicit failure states.

    CREDIT_BACKEND_URL may include the backend's /api prefix. Legacy
    CREDIT_CATALOG_URL is used if no backend URL is configured. A Bearer JWT in
    CREDIT_BACKEND_TOKEN is required even for older, less restrictive backends.
    The caller must additionally protect access to this server-side credential.
    Only a primary company GET 404 means not_found. An absent legacy finances
    route is optional; authorization and transport failures remain explicit.
    """
    result = {
        "status": "not_configured",
        "company": None,
        "missing_fields": ["credit_rating", "business_age_months"],
    }
    base = (
        os.getenv("CREDIT_BACKEND_URL", "").strip()
        or os.getenv("CREDIT_CATALOG_URL", "").strip()
    )
    token = os.getenv("CREDIT_BACKEND_TOKEN", "").strip()
    if not base or not token:
        return result
    try:
        if not isinstance(company_id, str):
            raise TypeError("company id must be a UUID string")
        wanted_id = UUID(company_id)
        parsed = urlsplit(base)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("invalid backend URL")
        timeout = float(os.getenv("CREDIT_BACKEND_TIMEOUT_SECONDS", "3"))
        if not math.isfinite(timeout) or not 0 < timeout <= 10:
            raise ValueError("invalid backend timeout")
        if "\r" in token or "\n" in token:
            raise ValueError("invalid backend token")
        url = base.rstrip("/") + "/companies/" + str(wanted_id)
        with httpx.Client(
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
            headers={"Accept": "application/json", "Authorization": "Bearer " + token},
        ) as client:
            company = _Company.model_validate(_read(client, url))
            if company.id != wanted_id:
                raise ValueError("backend returned a different company")
            finances = _read(client, url + "/finances", optional=True)
        safe = company.model_dump(mode="json", exclude_none=True)
        if finances is not None:
            summary = _Finances.model_validate(finances)
            if summary.company_id != wanted_id:
                raise ValueError("backend returned different company finances")
            safe["finances"] = [m.model_dump(mode="json") for m in summary.months]
            if summary.recommended_strategy is not None:
                safe["recommended_strategy"] = summary.recommended_strategy
        missing = [field for field in result["missing_fields"] if field not in safe]
        return {"status": "ok", "company": safe, "missing_fields": missing}
    except _NotFound:
        return {**result, "status": "not_found"}
    except _Unauthorized:
        return {**result, "status": "unauthorized"}
    except (httpx.HTTPError, OSError, ValueError, TypeError, ValidationError):
        return {**result, "status": "unavailable"}
