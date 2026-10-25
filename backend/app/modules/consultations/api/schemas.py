import uuid
from typing import Annotated

from pydantic import Field, StringConstraints

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.companies.domain.constants import Strategy
from app.modules.consultations.domain.constants import MessageRole


class ConsultationCreate(CustomModel):
    company_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        examples=["cafe"],
        description="Компания диалога — её id или код (cafe, build, shop); null — общий вопрос",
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
    # Пробелы по краям обрезаются: сообщение из одних пробелов модели не отправляем — это 422
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)] = Field(
        examples=["Нужно 3 млн на закупку товара на 2 года"]
    )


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
