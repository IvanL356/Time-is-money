"""Контракт с ИИ-ассистентом (ML-команда, задача chat): docs/ML_INTEGRATION.md."""

from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.companies.domain.constants import BusinessSize, LegalForm, Strategy
from app.modules.companies.domain.values import FinanceMonth
from app.modules.consultations.domain.constants import DialogueStage, MessageRole


class AgentMessage(CustomModel):
    role: MessageRole
    content: str


class AgentCompanyContext(CustomModel):
    """Только то, что нужно модели для ответа: без id и контактов (минимизация ПД)."""

    name: str
    legal_form: LegalForm
    activity: str
    business_age_months: int | None
    annual_revenue: int
    business_size: BusinessSize
    finances: list[FinanceMonth]
    recommended_strategy: Strategy | None


class AgentContext(CustomModel):
    company: AgentCompanyContext | None
    strategy: Strategy | None = None


class AgentRequest(CustomModel):
    messages: list[AgentMessage]
    context: AgentContext


class ExtractedLoanParams(CustomModel):
    amount: int | None = None
    term_months: int | None = None
    purpose: CreditPurpose | None = None
    has_collateral: bool | None = None  # None — клиент ещё не сказал

    @property
    def is_complete(self) -> bool:
        return None not in (self.amount, self.term_months, self.purpose)


class AgentBusiness(CustomModel):
    """Сведения о бизнесе, которые ассистент узнал из диалога (у чата без компании — от клиента)."""

    legal_form: LegalForm | None = None
    industry: str | None = None
    annual_revenue: int | None = None
    business_age_months: int | None = None


class AgentReply(CustomModel):
    content: str = Field(min_length=1)
    extracted: ExtractedLoanParams = ExtractedLoanParams()
    stage: DialogueStage | None = None
    goal: str | None = None  # цель словами клиента — пока модель не определила категорию
    business: AgentBusiness | None = None
    missing_fields: list[str] = Field(default_factory=list)  # коды FIELD_LABELS
    unknown_fields: list[str] = Field(default_factory=list)  # клиент ответил «не знаю»
