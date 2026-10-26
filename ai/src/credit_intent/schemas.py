"""Shared conversation and loan data contracts; importing them loads no model."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .strategies import CalculatorChoice, StrategyLimits


class SlotValues(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: int | None = Field(default=None, gt=0, strict=True)
    term_months: int | None = Field(default=None, ge=1, le=360, strict=True)
    monthly_revenue: int | None = Field(default=None, ge=0, strict=True)
    annual_revenue: int | None = Field(default=None, ge=0, strict=True)
    business_age_months: int | None = Field(default=None, ge=0, le=2400, strict=True)
    credit_rating: Literal["A", "B", "C", "D"] | None = None
    legal_form: Literal["ip", "ooo", "ao"] | None = None
    collateral: Literal["yes", "none"] | None = None
    industry: str | None = Field(default=None, min_length=1, max_length=128)


class FinanceMonth(BaseModel):
    month: str = Field(max_length=10)
    revenue: int = Field(ge=0)
    profit: int
    pmkm: float | None = Field(default=None, allow_inf_nan=False)


class CompanyContext(BaseModel):
    # Accept both data_base's old profile and backend's current monolith context.
    model_config = ConfigDict(extra="ignore")
    name: str | None = Field(default=None, max_length=255)
    legal_form: Literal["ip", "ooo", "ao"] | None = None
    activity: str | None = Field(default=None, max_length=255)
    industry: str | None = Field(default=None, max_length=255)
    annual_revenue: int | None = Field(default=None, ge=0)
    business_age_months: int | None = Field(default=None, ge=0, le=2400)
    credit_rating: Literal["A", "B", "C", "D"] | None = None
    business_size: Literal["micro", "small", "medium", "large"] | None = None
    has_collateral: bool | None = None
    finances: list[FinanceMonth] = Field(default_factory=list, max_length=12)
    recommended_strategy: Literal["profitability", "growth", "balance"] | None = None


class ChatContext(BaseModel):
    model_config = ConfigDict(extra="ignore")
    company: CompanyContext | None = None
    strategy: Literal["profitability", "growth", "balance"] | None = None
    strategy_limits: StrategyLimits | None = None
    calculator: CalculatorChoice | None = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def nonempty_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value.strip()


class ChatPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[ChatMessage] = Field(min_length=1, max_length=30)
    context: ChatContext = Field(default_factory=ChatContext)
    company_id: UUID | None = None
    available_data: list[str] = Field(default_factory=list, max_length=32)
    provided: dict = Field(default_factory=dict, max_length=8)
    denied: list[str] = Field(default_factory=list, max_length=32)

    @field_validator("messages")
    @classmethod
    def requires_user_turn(cls, messages: list[ChatMessage]) -> list[ChatMessage]:
        if not any(message.role == "user" for message in messages):
            raise ValueError("chat requires a user message")
        return messages
