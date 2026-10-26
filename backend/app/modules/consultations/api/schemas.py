import uuid

from pydantic import Field

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.companies.domain.constants import Strategy
from app.modules.consultations.domain.constants import MessageRole


class ConsultationCreate(CustomModel):
    company_id: uuid.UUID | None = Field(
        default=None, description="Своя компания, о которой консультация; null — общий вопрос"
    )
    title: str | None = Field(default=None, max_length=255)


class ConsultationRead(CustomModel):
    id: uuid.UUID
    company_id: uuid.UUID | None
    title: str
    strategy: Strategy | None = Field(description="Выбранная стратегия развития; null — ещё не выбрана")
    created_at: UtcDatetime
    updated_at: UtcDatetime


class MessageCreate(CustomModel):
    content: str = Field(min_length=1, max_length=4000, examples=["Нужно 3 млн на закупку товара на 2 года"])


class StrategyChoice(CustomModel):
    strategy: Strategy


class MessageRead(CustomModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    strategy: Strategy | None
    payload: dict | None
    created_at: UtcDatetime


class ExchangeRead(CustomModel):
    user_message: MessageRead
    assistant_message: MessageRead


class GuestSession(CustomModel):
    access_token: str
    token_type: str = "bearer"


class ApplicationFromConsultation(CustomModel):
    product_slug: str = Field(max_length=64, examples=["working-capital"], description="Продукт из подбора")
