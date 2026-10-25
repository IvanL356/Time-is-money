"""Сценарий консультации: сообщение → ИИ-ассистент → (подбор кредита) → журнал."""

import time
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.companies.application import services as companies
from app.modules.companies.domain.constants import Strategy, business_size_by_revenue
from app.modules.companies.domain.values import CompanyProfile
from app.modules.consultations.application.ports import AssistantAgent
from app.modules.consultations.domain.constants import CHAT_RECOMMENDATIONS_LIMIT, DEFAULT_TITLE, MessageRole
from app.modules.consultations.domain.errors import ConsultationCompanyRequired, ConsultationNotFound
from app.modules.consultations.domain.payload import reply_payload
from app.modules.consultations.domain.stub_agent import strategy_message
from app.modules.consultations.domain.values import (
    AgentBusiness,
    AgentCompanyContext,
    AgentContext,
    AgentMessage,
    AgentRequest,
)
from app.modules.consultations.infrastructure import repository
from app.modules.consultations.infrastructure.config import assistant_settings
from app.modules.consultations.infrastructure.models import (
    Consultation,
    ConsultationMessage,
    RecommendationItem,
    RecommendationRun,
)
from app.modules.recommendations.application import services as recommendations
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.domain.values import Borrower, LoanRequest, RecommendationResult


async def create_consultation(
    session: AsyncSession, guest_session_id: uuid.UUID, company_ref: str | None, title: str | None
) -> Consultation:
    company_id = None
    if company_ref:
        # Компания по id или коду (cafe); нет такой — CompanyNotFound (404)
        company_id = (await companies.get_company(session, company_ref)).id
    consultation = Consultation(
        id=uuid.uuid4(),
        guest_session_id=guest_session_id,
        company_id=company_id,
        title=title or DEFAULT_TITLE,
    )
    session.add(consultation)
    await session.commit()
    await session.refresh(consultation)
    return consultation


async def list_consultations(session: AsyncSession, guest_session_id: uuid.UUID) -> list[Consultation]:
    return await repository.list_by_guest(session, guest_session_id)


async def get_consultation(
    session: AsyncSession, consultation_id: uuid.UUID, guest_session_id: uuid.UUID
) -> Consultation:
    consultation = await repository.get_owned(session, consultation_id, guest_session_id)
    if consultation is None:
        raise ConsultationNotFound()
    return consultation


async def list_messages(session: AsyncSession, consultation: Consultation) -> list[ConsultationMessage]:
    return await repository.list_messages(session, consultation.id)


async def send_message(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    consultation: Consultation,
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
        profile = await companies.get_profile(core_session, consultation.company_id)
    history = await repository.list_messages(
        core_session, consultation.id, assistant_settings.ASSISTANT_HISTORY_LIMIT
    )
    # Фиксируем сообщение и отпускаем соединение до вызова модели: модель может отвечать
    # десятки секунд, держать всё это время открытую транзакцию нельзя. Если модель упадёт,
    # сообщение пользователя останется в истории — его можно повторить.
    await core_session.commit()

    started = time.monotonic()
    reply = await agent.reply(
        AgentRequest(
            messages=[AgentMessage(role=m.role, content=m.content) for m in history],
            context=AgentContext(
                company=AgentCompanyContext.model_validate(profile.model_dump()) if profile else None,
                strategy=consultation.strategy,
            ),
        )
    )
    latency_ms = round((time.monotonic() - started) * 1000)

    recommendation = None
    # Ассистент собрал сумму, срок и цель — сразу считаем подбор, фронт рисует карточки из payload.
    # Без компании подбираем по тому, что гость рассказал о бизнесе; неизвестное — в warnings
    extracted = reply.extracted
    if extracted.is_complete:
        borrower = recommendations.borrower_from_profile(profile) if profile else _borrower(reply.business)
        loan = LoanRequest(
            amount=extracted.amount,
            term_months=extracted.term_months,
            purpose=extracted.purpose,
            has_collateral=bool(extracted.has_collateral),
        )
        result = await recommendations.recommend(catalog_session, borrower, loan, scorer)
        recommendation = result.model_copy(update={"items": result.items[:CHAT_RECOMMENDATIONS_LIMIT]})

    payload = reply_payload(
        agent.name,
        reply,
        business=_business(profile, reply.business),
        recommendations=recommendation.model_dump(mode="json") if recommendation else None,
    )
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
    if recommendation:  # пустой подбор тоже пишем: «ничего не нашлось» — полезный сигнал аналитике
        await _log_recommendation(core_session, assistant_message.id, recommendation)
    consultation.updated_at = datetime.now(UTC)
    await core_session.commit()
    return user_message, assistant_message


async def choose_strategy(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    consultation: Consultation,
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
        strategy_message(strategy),
        agent,
        scorer,
        strategy=strategy,
    )


def _borrower(business: AgentBusiness | None) -> Borrower:
    """Заёмщик чата без компании — со слов гостя. Чего он не назвал, остаётся неизвестным."""
    if business is None:
        return Borrower()
    revenue = business.annual_revenue
    return Borrower(
        legal_form=business.legal_form,
        activity=business.industry,
        annual_revenue=revenue,
        business_size=business_size_by_revenue(revenue) if revenue is not None else None,
        business_age_months=business.business_age_months,
    )


def _business(profile: CompanyProfile | None, business: AgentBusiness | None) -> dict | None:
    """Сведения о бизнесе для «Деталей подбора»: из базы, если чат о компании, иначе — со слов гостя."""
    if profile:
        business = AgentBusiness(
            legal_form=profile.legal_form,
            industry=profile.activity,
            annual_revenue=profile.annual_revenue,
            business_age_months=profile.business_age_months,
        )
    return business.model_dump(mode="json") if business else None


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
