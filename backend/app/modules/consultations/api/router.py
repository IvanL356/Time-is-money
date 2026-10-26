from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.database import CatalogDb, CoreDb
from app.modules.applications.application import services as applications
from app.modules.applications.application import views as application_views
from app.modules.applications.domain.values import ApplicationView
from app.modules.companies.domain.constants import CompanyPermission
from app.modules.consultations.api.dependencies import OwnedConsultation
from app.modules.consultations.api.schemas import (
    ApplicationFromConsultation,
    ConsultationCreate,
    ConsultationRead,
    ExchangeRead,
    GuestSession,
    MessageCreate,
    MessageRead,
    StrategyChoice,
)
from app.modules.consultations.application import services
from app.modules.consultations.application.agents import get_agent
from app.modules.consultations.application.ports import AssistantAgent
from app.modules.consultations.infrastructure.models import ConsultationMessage
from app.modules.identity.api.dependencies import ClientUser, CurrentUser
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.application.scorers import get_scorer

router = APIRouter(prefix="/consultations", tags=["Консультации"])

Agent = Annotated[AssistantAgent, Depends(get_agent)]
Scorer = Annotated[CreditScorer, Depends(get_scorer)]


def _exchange(user_message: ConsultationMessage, assistant_message: ConsultationMessage) -> ExchangeRead:
    return ExchangeRead(
        user_message=MessageRead.model_validate(user_message),
        assistant_message=MessageRead.model_validate(assistant_message),
    )


@router.post("", response_model=ConsultationRead, status_code=status.HTTP_201_CREATED)
async def create_consultation(data: ConsultationCreate, user: ClientUser, session: CoreDb):
    """Новая консультация — о своей компании или общий вопрос (company_id = null)."""
    return await services.create_consultation(session, user.id, data.company_id, data.title)


@router.get("", response_model=list[ConsultationRead])
async def list_consultations(user: CurrentUser, session: CoreDb):
    """Консультации текущего пользователя, новые сверху."""
    return await services.list_consultations(session, user.id)


@router.get("/{consultation_id}", response_model=ConsultationRead)
async def get_consultation(consultation: OwnedConsultation):
    """Консультация: компания, выбранная стратегия, время последнего сообщения."""
    return consultation


@router.get("/{consultation_id}/messages", response_model=list[MessageRead])
async def list_messages(consultation: OwnedConsultation, session: CoreDb):
    """История консультации: сообщения пользователя и ассистента, подборы в них."""
    return await services.list_messages(session, consultation)


@router.post("/{consultation_id}/messages", response_model=ExchangeRead)
async def send_message(
    data: MessageCreate,
    consultation: OwnedConsultation,
    user: CurrentUser,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    agent: Agent,
    scorer: Scorer,
):
    """Сообщение ассистенту. В `assistant_message.payload` — извлечённые параметры кредита
    и, если их достаточно, готовый подбор (он же пишется в журнал подборов)."""
    return _exchange(
        *await services.send_message(
            core_db, catalog_db, consultation, user.full_name, data.content, agent, scorer
        )
    )


@router.post("/{consultation_id}/strategy", response_model=ExchangeRead)
async def choose_strategy(
    data: StrategyChoice,
    consultation: OwnedConsultation,
    user: CurrentUser,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    agent: Agent,
    scorer: Scorer,
):
    """Нажата кнопка стратегии развития: выбор запоминается, ассистент отвечает советом с учётом
    вида деятельности и показателей компании. Сменить стратегию — тот же запрос."""
    return _exchange(
        *await services.choose_strategy(
            core_db, catalog_db, consultation, user.full_name, data.strategy, agent, scorer
        )
    )


@router.post(
    "/{consultation_id}/application", response_model=ApplicationView, status_code=status.HTTP_201_CREATED
)
async def create_application(
    data: ApplicationFromConsultation,
    consultation: OwnedConsultation,
    user: CurrentUser,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    response: Response,
):
    """Оформить заявку по итогам консультации: сумма, срок и цель — из диалога, продукт — из
    подбора. Создаётся черновик, его остаётся проверить и отправить."""
    application_id = await services.create_application(
        core_db, catalog_db, consultation, user.id, data.product_slug
    )
    application, membership = await applications.access(
        core_db, application_id, user.id, CompanyPermission.VIEW
    )
    response.headers["ETag"] = f'"{application.version}"'
    return await application_views.view(core_db, catalog_db, application, membership, user.id)


# --- Ассистент по адресам прежнего бэкенда ---------------------------------------------------
# Фронтенд (src/api/assistant.ts) зовёт /assistant/guest-session и /assistant/chats/... — это те же
# консультации. В схеме API их нет: контракт — /consultations, здесь только совместимость

assistant_router = APIRouter(prefix="/assistant", tags=["Консультации"], include_in_schema=False)


@assistant_router.post("/guest-session", response_model=GuestSession)
async def guest_session(session: CoreDb):
    """Гостевая сессия ассистента: на демо-стенде (DEMO_OPEN_ACCESS) — токен собственника
    сценариев, иначе 403 guest_session_disabled — нужен обычный вход."""
    return GuestSession(access_token=await services.guest_session(session))


for _path, _endpoint, _method, _model, _status in (
    ("/chats", create_consultation, "POST", ConsultationRead, status.HTTP_201_CREATED),
    ("/chats", list_consultations, "GET", list[ConsultationRead], status.HTTP_200_OK),
    ("/chats/{consultation_id}", get_consultation, "GET", ConsultationRead, status.HTTP_200_OK),
    ("/chats/{consultation_id}/messages", list_messages, "GET", list[MessageRead], status.HTTP_200_OK),
    ("/chats/{consultation_id}/messages", send_message, "POST", ExchangeRead, status.HTTP_200_OK),
    ("/chats/{consultation_id}/strategy", choose_strategy, "POST", ExchangeRead, status.HTTP_200_OK),
):
    assistant_router.add_api_route(
        _path, _endpoint, methods=[_method], response_model=_model, status_code=_status
    )
