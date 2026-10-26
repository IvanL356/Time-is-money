"""Пересказ решения банка простым языком: шаблон по умолчанию, ИИ-модель — если включена.

ИИ в решении не участвует: модель получает уже принятое решение и только пересказывает его.
Персональных данных модель не получает — ни названия компании (у ИП это имя человека), ни ИНН,
ни имён. Нужно больше — просит через need_data, и бэкенд выдаёт только поля из ALLOWED_DATA.
Модель не ответила — клиент сразу получает шаблонный пересказ, а не ошибку.
"""

import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.integrations.ml.errors import MLBadResponse, MLUnavailable
from app.integrations.ml.transports import get_transport
from app.modules.applications.application import views
from app.modules.applications.application.services import access
from app.modules.applications.domain.errors import DecisionNotReady
from app.modules.applications.domain.explanation import template_explanation
from app.modules.applications.domain.statuses import STATUS_INFO
from app.modules.applications.domain.values import DecisionView, ExplanationView
from app.modules.applications.infrastructure import repository
from app.modules.applications.infrastructure.config import ExplainerBackend, explainer_settings
from app.modules.applications.infrastructure.model_explainer import ModelExplainer
from app.modules.applications.infrastructure.models import Application
from app.modules.catalog.application import services as catalog
from app.modules.companies.domain.constants import CompanyPermission
from app.modules.decisions.application import services as decisions

logger = logging.getLogger(__name__)

# Что модель может попросить дополнительно (need_data) — без персональных данных
ALLOWED_DATA = frozenset({"company.profile", "company.finances", "application.history", "product"})
PROFILE_FIELDS = (
    "legal_form",
    "activity",
    "business_size",
    "business_age_months",
    "employees_count",
    "annual_revenue",
)


def _payload(decision: DecisionView, application: Application, template: str) -> dict[str, Any]:
    offer = decision.offer
    return {
        "language": "ru",
        "decision": {
            "outcome": decision.outcome,
            "outcome_title": decision.outcome_title,
            "origin": decision.origin,
            "manager_comment": decision.comment,
            "offer": offer.model_dump(mode="json") if offer else None,
            "reasons": [reason.text for reason in decision.reasons],
            "hints": decision.hints,
            "factors": [
                factor.model_dump(mode="json", include={"title", "value_text", "impact", "explanation"})
                for factor in (decision.risk.factors[:5] if decision.risk else [])
            ],
        },
        "request": {
            "product_slug": application.product_slug,
            "amount": application.amount,
            "term_months": application.term_months,
            "purpose": application.purpose,
        },
        "template": template,  # шаблонный пересказ: модель может взять его за основу
        "available_data": sorted(ALLOWED_DATA),
    }


def _provider(session: AsyncSession, catalog_session: AsyncSession, application: Application):
    """Читает из БД только то, что модель попросила и что ей можно (через бэкенд, не напрямую)."""
    snapshot = application.company_snapshot or {}

    async def provide(fields: list[str]) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if "company.profile" in fields:
            data["company.profile"] = {field: snapshot.get(field) for field in PROFILE_FIELDS}
        if "company.finances" in fields:
            data["company.finances"] = [
                {"month": month["month"], "revenue": month["revenue"], "profit": month["profit"]}
                for month in snapshot.get("finances") or []
            ]
        if "application.history" in fields:
            data["application.history"] = [
                {"at": event.created_at.isoformat(), "status": STATUS_INFO[event.to_status].title}
                for event in await repository.events(session, application.id)
            ]
        if "product" in fields and application.product_slug:
            product = await catalog.get_product_by_slug(catalog_session, application.product_slug)
            data["product"] = product.model_dump(
                mode="json",
                include={
                    "name",
                    "description",
                    "rate_from",
                    "rate_to",
                    "min_amount",
                    "max_amount",
                    "max_term_months",
                },
            )
        return data

    return provide


def get_explainer() -> ModelExplainer | None:
    """EXPLAINER_BACKEND=ml — ИИ-модель, иначе только шаблон."""
    if explainer_settings.EXPLAINER_BACKEND != ExplainerBackend.ML:
        return None
    return ModelExplainer(get_transport(explainer_settings.EXPLAIN_TIMEOUT_SECONDS))


async def explain(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application: Application,
    explainer: ModelExplainer | None,
) -> ExplanationView:
    history = await repository.events(session, application.id)
    names = await views.product_names(catalog_session)
    decision = await views.client_decision(session, application, history, names)
    row = await decisions.latest(session, application.id)
    if decision is None or row is None:
        raise DecisionNotReady()
    if row.explanation:
        return ExplanationView(
            decision_id=row.id,
            text=row.explanation,
            source="model",
            fallback=False,
            generated_at=row.explained_at,
        )
    template = template_explanation(decision)
    if explainer is None:
        return ExplanationView(
            decision_id=row.id, text=template, source="template", fallback=False, generated_at=utcnow()
        )
    try:
        text = await explainer.explain(
            _payload(decision, application, template),
            allowed=ALLOWED_DATA,
            provide=_provider(session, catalog_session, application),
        )
    except (MLUnavailable, MLBadResponse):
        logger.warning("Заявка %s: ИИ не пересказал решение — показан шаблон", application.id)
        return ExplanationView(
            decision_id=row.id, text=template, source="template", fallback=True, generated_at=utcnow()
        )
    await decisions.save_explanation(session, row.id, text)
    return ExplanationView(
        decision_id=row.id, text=text, source="model", fallback=False, generated_at=utcnow()
    )


async def explain_for_user(
    session: AsyncSession,
    catalog_session: AsyncSession,
    application_id: uuid.UUID,
    user_id: uuid.UUID,
    explainer: ModelExplainer | None,
) -> ExplanationView:
    application, _membership = await access(session, application_id, user_id, CompanyPermission.VIEW)
    return await explain(session, catalog_session, application, explainer)
