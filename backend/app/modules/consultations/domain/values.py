"""Контракт с ИИ-ассистентом (ML-команда, задача chat): docs/ML_INTEGRATION.md."""

from typing import Any

from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.companies.domain.constants import LegalForm, Strategy
from app.modules.companies.domain.values import FinanceMonth
from app.modules.consultations.domain.constants import MessageRole


class AgentMessage(CustomModel):
    role: MessageRole
    content: str


class AgentCompanyContext(CustomModel):
    """Только то, что нужно модели для ответа: без id и контактов (минимизация ПД)."""

    name: str
    legal_form: LegalForm
    activity: str
    annual_revenue: int
    finances: list[FinanceMonth]
    recommended_strategy: Strategy | None


class AgentContext(CustomModel):
    user_name: str
    company: AgentCompanyContext | None
    strategy: Strategy | None = None


class AgentRequest(CustomModel):
    messages: list[AgentMessage]
    context: AgentContext


class ExtractedLoanParams(CustomModel):
    amount: int | None = None
    term_months: int | None = None
    purpose: CreditPurpose | None = None

    @property
    def is_complete(self) -> bool:
        return None not in (self.amount, self.term_months, self.purpose)


class AgentReply(CustomModel):
    content: str
    extracted: ExtractedLoanParams = ExtractedLoanParams()
    # Что ещё вернула модель (у «Виктора» — strategies, scenario, assistant_name…): уходит в payload
    # сообщения без разбора, бэкенд на эти поля не опирается
    extras: dict[str, Any] = Field(default_factory=dict)
