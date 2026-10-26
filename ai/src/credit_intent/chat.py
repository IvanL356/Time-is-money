"""Local collection, trained intent inference and database product matching."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .catalog import retrieve_catalog
from .schemas import (
    ChatContext,
    ChatMessage,
    ChatPayload,
    CompanyContext,
    FinanceMonth,
    SlotValues,
)
from .slots import SLOT_NAMES

# Preserve imports used by the HTTP wrapper while keeping shared schemas model-free.
__all__ = [
    "ChatContext",
    "ChatMessage",
    "ChatPayload",
    "CompanyContext",
    "FinanceMonth",
    "ModelUnavailable",
    "SlotValues",
    "StartPayload",
    "collect",
    "company_slots",
    "consult",
    "dialogue_backend",
    "loan_purpose",
    "merge_parameters",
    "reply_to_chat",
    "start_chat",
]


def dialogue_backend() -> str:
    """Read each request's explicit mode; production defaults to local rules."""
    backend = os.getenv("CREDIT_DIALOGUE_BACKEND", "local").strip().lower()
    if backend not in {"local", "remote"}:
        raise ModelUnavailable("invalid_dialogue_backend")
    return backend


def collect(dialogue: list[dict], known_slots: dict, context: dict) -> dict:
    """Keep one patchable facade while choosing an explicit dialogue backend."""
    if dialogue_backend() == "remote":
        from .intake import collect as collector
    else:
        from .local_intake import collect as collector
    return collector(dialogue, known_slots, context)


def consult(text: str, result: dict) -> dict:
    if dialogue_backend() == "remote":
        from .agent import consult as adviser
    else:
        from .local_adviser import consult as adviser
    return adviser(text, result)


def _phrase_collecting(
    response: dict, *, dialogue: list[dict] | None = None, facts: dict | None = None
) -> dict:
    """Generate from the actual conversation while keeping intake authoritative."""
    if response["stage"] != "collecting" or dialogue_backend() != "local":
        return response
    from .local_language import converse_question

    missing = response.get("missing_fields", [])
    if not dialogue:
        response.update(question_backend="deterministic", question_error=None)
        return response
    question = converse_question(dialogue, missing, facts or {}, response["content"])
    response["content"] = question["content"]
    response["question_backend"] = question["backend"]
    response["question_error"] = question["error"]
    response["question_mode"] = question.get("mode")
    return response


class StartPayload(BaseModel):
    """Opening context contains no user turn or fabricated loan application."""

    model_config = ConfigDict(extra="forbid")
    context: ChatContext = Field(default_factory=ChatContext)
    company_id: UUID | None = None


def start_chat(payload: dict) -> dict:
    """Explain required information before the user has written anything."""
    request = StartPayload.model_validate(payload)
    context = request.context.model_dump(exclude_none=True)
    # A persisted dashboard strategy must not replace a new application's intro.
    context["strategy"] = None
    trusted = SlotValues.model_validate(
        company_slots(context.get("company"))
    ).model_dump(exclude_none=True)
    intake = collect([], trusted, context)
    if (
        intake.get("status") != "ok"
        or intake.get("stage") != "collecting"
        or not isinstance(intake.get("content"), str)
        or not intake["content"].strip()
    ):
        raise ModelUnavailable("intake_unavailable")
    return _phrase_collecting(
        {
            "content": intake["content"],
            "extracted": {"amount": None, "term_months": None, "purpose": None},
            "business": _business(trusted),
            "stage": "collecting",
            "missing_fields": intake.get("missing_fields", []),
            "unknown_fields": intake.get("unknown_fields", []),
            "assistant_backend": dialogue_backend(),
        }
    )


class ModelUnavailable(RuntimeError):
    pass


def company_slots(company: dict | None) -> dict:
    if not company:
        return {}
    fields = ("legal_form", "annual_revenue", "business_age_months", "credit_rating")
    values = {key: company[key] for key in fields if company.get(key) is not None}
    industry = company.get("activity") or company.get("industry")
    if industry:
        values["industry"] = industry
    if isinstance(company.get("has_collateral"), bool):
        values["collateral"] = "yes" if company["has_collateral"] else "none"
    return values


def merge_parameters(result: dict, updates: dict, company: dict | None = None) -> None:
    slots = {**result.get("slots", {}), **updates, **company_slots(company)}
    result["slots"] = slots
    missing = [key for key in SLOT_NAMES if slots.get(key) is None]
    if slots.get("annual_revenue") is not None and "monthly_revenue" in missing:
        missing.remove("monthly_revenue")
    result["missing_slots"] = missing


def loan_purpose(result: dict, text: str) -> str | None:
    if result.get("needs_clarification"):
        return None
    direct = {
        "working_capital": "working_capital",
        "overdraft": "cash_gap",
        "refinance": "refinancing",
    }
    if result["intent"] in direct:
        return direct[result["intent"]]
    if result["intent"] == "investment":
        if re.search(r"недвиж|помещени[ея].*куп|куп.*помещени", text, re.IGNORECASE):
            return "real_estate"
        if re.search(r"оборуд|станок|станки|техник|транспорт", text, re.IGNORECASE):
            return "equipment"
        if re.search(r"ремонт|расшир|откры|точк|развит", text, re.IGNORECASE):
            return "expansion"
    return None


def _business(slots: dict) -> dict:
    fields = (
        "legal_form",
        "industry",
        "business_age_months",
        "credit_rating",
        "annual_revenue",
    )
    business = {key: slots.get(key) for key in fields}
    if business["annual_revenue"] is None and slots.get("monthly_revenue") is not None:
        business["annual_revenue"] = slots["monthly_revenue"] * 12
    return business


def _packet(goal: str, slots: dict, company: dict | None) -> str:
    """Classify the validated application rather than a short follow-up answer."""
    return (
        "Цель кредита: " + goal + "\n"
        "Параметры заявки: "
        + json.dumps(slots, ensure_ascii=False, sort_keys=True)
        + "\nДанные бизнеса: "
        + json.dumps(company or {}, ensure_ascii=False, sort_keys=True)
    )


def reply_to_chat(
    payload: dict,
    classifier_factory: Callable,
    *,
    known_slots: dict | None = None,
    include_prediction: bool = False,
    retrieve_products: bool = True,
) -> dict:
    request = ChatPayload.model_validate(payload)
    dialogue = [message.model_dump() for message in request.messages]
    user_messages = [
        message.content for message in request.messages if message.role == "user"
    ]
    context = request.context.model_dump(exclude_none=True)
    company = context.get("company")

    # Only externally supplied/backend facts are pinned. Dialogue facts belong to
    # intake, so a later answer can correct an earlier amount, term or business age.
    explicit = SlotValues.model_validate(known_slots or {}).model_dump(
        exclude_none=True
    )
    trusted = SlotValues.model_validate(
        {**explicit, **company_slots(company)}
    ).model_dump(exclude_none=True)
    intake = collect(dialogue, trusted, context)
    if intake.get("status") != "ok" or intake.get("stage") not in {
        "collecting",
        "ready",
        "strategy",
    }:
        raise ModelUnavailable("intake_unavailable")
    if not isinstance(intake.get("content"), str) or not intake["content"].strip():
        raise ModelUnavailable("intake_unavailable")
    slots = SlotValues.model_validate(intake.get("slots", {})).model_dump(
        exclude_none=True
    )
    slots = {**slots, **trusted}
    stage = intake["stage"]
    response = {
        "content": intake["content"],
        "extracted": {
            "amount": slots.get("amount"),
            "term_months": slots.get("term_months"),
            "purpose": None,
        },
        "business": _business(slots),
        "stage": stage,
        "missing_fields": intake.get("missing_fields", []),
        "unknown_fields": intake.get("unknown_fields", []),
        "assistant_backend": dialogue_backend(),
    }
    if include_prediction:
        response["prediction"] = None
    if stage != "ready":
        return _phrase_collecting(
            response,
            dialogue=dialogue,
            facts={**slots, "goal": intake.get("goal")},
        )

    goal = intake.get("goal")
    if (
        not isinstance(goal, str)
        or not goal.strip()
        or slots.get("amount") is None
        or slots.get("term_months") is None
    ):
        raise ModelUnavailable("intake_unavailable")
    # Loading the frozen local model is deliberately inside the ready branch.
    canonical = _packet(goal, slots, company)
    result = classifier_factory().predict_with_agent(canonical, consult=False)
    result["slots"] = {}
    merge_parameters(result, slots, company)
    unknown = set(intake.get("unknown_fields", []))
    if "revenue" in unknown:
        unknown.update({"annual_revenue", "monthly_revenue"})
    result["missing_slots"] = [
        key for key in result["missing_slots"] if key not in unknown
    ]
    uncertain = result["needs_clarification"] or result["intent"] == "consultation"
    if retrieve_products and uncertain:
        result["catalog"] = {
            "status": "needs_clarification",
            "products": [],
            "source": "data_base",
            "is_credit_decision": False,
        }
    elif retrieve_products:
        result["catalog"] = retrieve_catalog(
            result["intent"],
            result["slots"],
            needs_clarification=False,
        )
    else:
        result["catalog"] = None
    result["context"] = context
    result["dialogue"] = dialogue
    agent = consult("\n".join(user_messages)[-12_000:], result)
    if agent.get("status") != "ok":
        raise ModelUnavailable("consultant_unavailable")
    result["agent"] = agent
    response.update(content=agent["question"], business=_business(result["slots"]))
    response["extracted"]["purpose"] = loan_purpose(result, goal)
    response["catalog"] = result["catalog"]
    if uncertain and dialogue_backend() == "local":
        response["stage"] = "collecting"
        response["missing_fields"] = ["goal"]
    if include_prediction:
        response["prediction"] = result
    return _phrase_collecting(
        response, dialogue=dialogue, facts={**slots, "goal": goal}
    )
