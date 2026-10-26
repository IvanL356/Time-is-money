"""Сценарий консультации: сообщение → ИИ-ассистент → (подбор кредита) → журнал."""

import time
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.applications.application import services as applications
from app.modules.applications.domain.statuses import STATUS_INFO
from app.modules.companies.application import services as companies
from app.modules.companies.domain.constants import Strategy
from app.modules.consultations.application.ports import AssistantAgent
from app.modules.consultations.domain.constants import DEFAULT_TITLE, MessageRole
from app.modules.consultations.domain.errors import (
    ConsultationCompanyRequired,
    ConsultationNotFound,
    GuestSessionDisabled,
    LoanParamsIncomplete,
)
from app.modules.consultations.domain.stub_agent import strategy_message
from app.modules.consultations.domain.values import (
    AgentCompanyContext,
    AgentContext,
    AgentMessage,
    AgentRequest,
    ExtractedLoanParams,
)
from app.modules.consultations.infrastructure import repository
from app.modules.consultations.infrastructure.config import assistant_settings
from app.modules.consultations.infrastructure.models import (
    Consultation,
    ConsultationMessage,
    RecommendationItem,
    RecommendationRun,
)
from app.modules.identity.application import services as identity
from app.modules.recommendations.application import services as recommendations
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.domain.values import LoanRequest, RecommendationResult


async def guest_session(session: AsyncSession) -> str:
    """Токен для гостевого чата фронтенда — только на демо-стенде (DEMO_OPEN_ACCESS)."""
    if not identity.demo_access_enabled():
        raise GuestSessionDisabled()
    return await identity.demo_session(session)


async def create_consultation(
    session: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID | None, title: str | None
) -> Consultation:
    if company_id:
        # Только о своей компании: чужая — CompanyNotFound (404). Внешний ключ в БД страхует ещё раз
        await companies.get_company(session, company_id, user_id)
    consultation = Consultation(
        id=uuid.uuid4(), user_id=user_id, company_id=company_id, title=title or DEFAULT_TITLE
    )
    session.add(consultation)
    await session.commit()
    await session.refresh(consultation)
    return consultation


async def list_consultations(session: AsyncSession, user_id: uuid.UUID) -> list[Consultation]:
    return await repository.list_by_user(session, user_id)


async def get_consultation(
    session: AsyncSession, consultation_id: uuid.UUID, user_id: uuid.UUID
) -> Consultation:
    consultation = await repository.get_owned(session, consultation_id, user_id)
    if consultation is None:
        raise ConsultationNotFound()
    return consultation


async def list_messages(session: AsyncSession, consultation: Consultation) -> list[ConsultationMessage]:
    return await repository.list_messages(session, consultation.id)


async def send_message(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    consultation: Consultation,
    user_name: str,
    content: str,
    agent: AssistantAgent,
    scorer: CreditScorer,
    strategy: Strategy | None = None,
) -> tuple[ConsultationMessage, ConsultationMessage]:
    user_message = ConsultationMessage(
        id=uuid.uuid4(),
        consultation_id=consultation.id,
        role=MessageRole.USER,
        content=content,
        strategy=strategy,
    )
    core_session.add(user_message)
    await core_session.flush()

    profile = None
    if consultation.company_id:
        profile = await companies.get_profile(core_session, consultation.company_id, consultation.user_id)
    history = await repository.list_messages(
        core_session, consultation.id, assistant_settings.ASSISTANT_HISTORY_LIMIT
    )
    # Фиксируем сообщение и отпускаем соединение до вызова модели: локальная LLM может
    # отвечать десятки секунд, держать всё это время открытую транзакцию нельзя.
    # Если модель упадёт, сообщение пользователя останется в истории — его можно повторить.
    await core_session.commit()

    started = time.monotonic()
    reply = await agent.reply(
        AgentRequest(
            messages=[AgentMessage(role=m.role, content=m.content) for m in history],
            context=AgentContext(
                user_name=user_name,
                company=AgentCompanyContext.model_validate(profile.model_dump()) if profile else None,
                strategy=consultation.strategy,
            ),
        ),
        _company_data(core_session, consultation.company_id, consultation.user_id)
        if consultation.company_id
        else None,
    )
    latency_ms = round((time.monotonic() - started) * 1000)

    # Поля ответа модели сверх текста (карточки стратегий «Виктора» и т. п.) — фронтенду как есть
    payload: dict = {
        **reply.extras,
        "agent": agent.name,
        "extracted": reply.extracted.model_dump(mode="json"),
    }
    if getattr(agent, "used_fallback", False):
        payload["fallback"] = True  # модель не ответила — ответил встроенный ассистент
    recommendation = None
    # Ассистент собрал все параметры — сразу считаем подбор, фронт рисует карточки из payload
    if profile and reply.extracted.is_complete:
        loan = LoanRequest.model_validate(reply.extracted.model_dump())
        recommendation = await recommendations.recommend(catalog_session, profile, loan, scorer)
        payload["recommendations"] = recommendation.model_dump(mode="json")

    assistant_message = ConsultationMessage(
        id=uuid.uuid4(),
        consultation_id=consultation.id,
        role=MessageRole.ASSISTANT,
        content=reply.content,
        agent=agent.name,
        latency_ms=latency_ms,
        payload=payload,
    )
    core_session.add(assistant_message)
    await core_session.flush()
    if recommendation:
        await _log_recommendation(core_session, assistant_message.id, recommendation)
    consultation.updated_at = datetime.now(UTC)
    await core_session.commit()
    return user_message, assistant_message


def _company_data(session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID):
    """need_data для ассистента: о чём модель может спросить — заявки компании пользователя
    и лимиты по стратегиям (с проверкой, что компания его). Читает бэкенд; в БД модель не ходит,
    персональных данных не получает."""

    async def provide(fields: list[str]) -> dict:
        data: dict = {}
        if "company.strategy_limits" in fields:
            limits = await applications.strategy_limits(session, company_id, user_id)
            data["company.strategy_limits"] = limits.model_dump(mode="json")
        if "company.applications" in fields:
            data["company.applications"] = [
                {
                    "number": application.number,
                    "status": STATUS_INFO[application.status].title,
                    "next_step": STATUS_INFO[application.status].next_step,
                    "product_slug": application.product_slug,
                    "amount": application.amount,
                    "term_months": application.term_months,
                    "updated_at": application.updated_at.isoformat(),
                }
                for application in await applications.list_for_company(session, company_id)
            ]
        return data

    return provide


async def choose_strategy(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    consultation: Consultation,
    user_name: str,
    strategy: Strategy,
    agent: AssistantAgent,
    scorer: CreditScorer,
) -> tuple[ConsultationMessage, ConsultationMessage]:
    """Кнопка стратегии: запоминаем выбор и просим ассистента о совете.
    Выбор попадает в журнал сообщением пользователя с заполненным strategy — так его видит и модель."""
    if consultation.company_id is None:
        raise ConsultationCompanyRequired()
    consultation.strategy = strategy  # сохранится вместе с сообщением пользователя
    return await send_message(
        core_session,
        catalog_session,
        consultation,
        user_name,
        strategy_message(strategy),
        agent,
        scorer,
        strategy=strategy,
    )


async def _log_recommendation(
    session: AsyncSession, message_id: uuid.UUID, recommendation: RecommendationResult
) -> None:
    """Подбор в журнал для аналитики: параметры запроса и продукты по местам."""
    loan = recommendation.request
    run = RecommendationRun(
        id=uuid.uuid4(),
        message_id=message_id,
        amount=loan.amount,
        term_months=loan.term_months,
        purpose=loan.purpose,
        has_collateral=loan.has_collateral,
        scorer=recommendation.scorer,
    )
    session.add(run)
    await session.flush()  # строка запуска нужна в БД раньше строк продуктов
    session.add_all(
        RecommendationItem(
            run_id=run.id,
            rank=rank,
            product_id=item.product.id,
            product_slug=item.product.slug,
            score=item.score,
            approval_probability=item.approval_probability,
            estimated_rate=item.estimated_rate,
            monthly_payment=item.monthly_payment,
        )
        for rank, item in enumerate(recommendation.items, start=1)
    )


async def create_application(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    consultation: Consultation,
    user_id: uuid.UUID,
    product_slug: str,
) -> uuid.UUID:
    """Черновик заявки из консультации: сумма, срок и цель — те, что понял ассистент, продукт —
    выбранный клиентом из подбора. Повторно вводить ничего не нужно."""
    if consultation.company_id is None:
        raise ConsultationCompanyRequired("Заявку можно создать из консультации о компании")
    params = ExtractedLoanParams()
    for message in reversed(await repository.list_messages(core_session, consultation.id)):
        extracted = (message.payload or {}).get("extracted")
        if message.role == MessageRole.ASSISTANT and extracted:
            params = ExtractedLoanParams.model_validate(extracted)
            break
    if not params.is_complete:
        raise LoanParamsIncomplete()
    prefill = {"product_slug": product_slug, **params.model_dump(mode="json")}
    application = await applications.create_draft(
        core_session, catalog_session, consultation.company_id, user_id, prefill
    )
    return application.id
