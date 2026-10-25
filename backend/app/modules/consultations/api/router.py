from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.database import CatalogDb, CoreDb
from app.modules.consultations.api.dependencies import OwnedConsultation
from app.modules.consultations.api.schemas import (
    ConsultationCreate,
    ConsultationRead,
    ExchangeRead,
    MessageCreate,
    MessageRead,
    StrategyChoice,
)
from app.modules.consultations.application import services
from app.modules.consultations.application.agents import get_agent
from app.modules.consultations.application.ports import AssistantAgent
from app.modules.consultations.infrastructure.models import ConsultationMessage
from app.modules.guests.api.dependencies import CurrentGuest
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.application.scorers import get_scorer

router = APIRouter(prefix="/chats", tags=["Консультации (чат с ассистентом)"])

Agent = Annotated[AssistantAgent, Depends(get_agent)]
Scorer = Annotated[CreditScorer, Depends(get_scorer)]


def _exchange(user_message: ConsultationMessage, assistant_message: ConsultationMessage) -> ExchangeRead:
    return ExchangeRead(
        user_message=MessageRead.model_validate(user_message),
        assistant_message=MessageRead.model_validate(assistant_message),
    )


@router.post("", response_model=ConsultationRead, status_code=status.HTTP_201_CREATED)
async def create_chat(data: ConsultationCreate, guest: CurrentGuest, session: CoreDb):
    """Новый диалог — о компании (`company_id`: `cafe` или id) или общий вопрос (`null`)."""
    return await services.create_consultation(session, guest.id, data.company_id, data.title)


@router.get("", response_model=list[ConsultationRead])
async def list_chats(guest: CurrentGuest, session: CoreDb):
    """Диалоги текущей гостевой сессии, новые сверху."""
    return await services.list_consultations(session, guest.id)


@router.get("/{chat_id}", response_model=ConsultationRead)
async def get_chat(consultation: OwnedConsultation):
    return consultation


@router.get("/{chat_id}/messages", response_model=list[MessageRead])
async def list_messages(consultation: OwnedConsultation, session: CoreDb):
    return await services.list_messages(session, consultation)


@router.post("/{chat_id}/messages", response_model=ExchangeRead)
async def send_message(
    data: MessageCreate,
    consultation: OwnedConsultation,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    agent: Agent,
    scorer: Scorer,
):
    """Сообщение ассистенту. В `assistant_message.payload` — извлечённые параметры кредита, чего
    не хватает для подбора и, когда сумма, срок и цель известны, готовый подбор (до пяти продуктов)."""
    return _exchange(
        *await services.send_message(core_db, catalog_db, consultation, data.content, agent, scorer)
    )


@router.post("/{chat_id}/strategy", response_model=ExchangeRead)
async def choose_strategy(
    data: StrategyChoice,
    consultation: OwnedConsultation,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    agent: Agent,
    scorer: Scorer,
):
    """Нажата кнопка стратегии развития: выбор запоминается, ассистент отвечает советом с учётом
    вида деятельности и показателей компании. Сменить стратегию — тот же запрос."""
    return _exchange(
        *await services.choose_strategy(core_db, catalog_db, consultation, data.strategy, agent, scorer)
    )
