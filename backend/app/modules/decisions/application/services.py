"""Кредитные решения — фасад модуля: автоматическое решение по политике и ручное решение
менеджера. Каждое решение — строка с версией и хешем политики (или автором и комментарием)."""

import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rules import load_rules, rules_settings
from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.catalog.domain.values import CreditProductData
from app.modules.decisions.domain.constants import OFFER_OUTCOMES, DecisionOrigin, DecisionOutcome
from app.modules.decisions.domain.policy import Decision, DecisionFacts, Offer, Policy, decide, parse_policy
from app.modules.decisions.infrastructure import repository
from app.modules.decisions.infrastructure.models import CreditDecision
from app.modules.scoring.domain.model import ScoreCard


@lru_cache
def active_policy() -> Policy:
    rules = load_rules(rules_settings.CREDIT_POLICY)
    return parse_policy(rules.data, rules.sha256)


def offer_valid_until() -> datetime:
    return datetime.now(UTC) + timedelta(days=active_policy().offer_valid_days)


def _row(
    application_id: uuid.UUID,
    *,
    origin: DecisionOrigin,
    outcome: DecisionOutcome,
    requested: tuple[str | None, int | None, int | None],
    offer: Offer | None,
    offer_product_id: uuid.UUID | None,
    reasons: list[dict],
    hints: list[str] | None,
    scoring_result_id: uuid.UUID | None = None,
    decided_by_id: uuid.UUID | None = None,
    comment: str | None = None,
) -> CreditDecision:
    policy = active_policy()
    slug, amount, term = requested
    return CreditDecision(
        id=uuid.uuid4(),
        application_id=application_id,
        scoring_result_id=scoring_result_id,
        origin=origin,
        outcome=outcome,
        policy_version=policy.version if origin == DecisionOrigin.AUTO else None,
        policy_hash=policy.sha256 if origin == DecisionOrigin.AUTO else None,
        decided_by_id=decided_by_id,
        requested_product_slug=slug,
        requested_amount=amount,
        requested_term_months=term,
        offer_product_id=offer_product_id if offer else None,
        offer_product_slug=offer.product_slug if offer else None,
        offer_amount=offer.amount if offer else None,
        offer_term_months=offer.term_months if offer else None,
        offer_rate=offer.rate if offer else None,
        offer_monthly_payment=offer.monthly_payment if offer else None,
        offer_valid_until=offer_valid_until() if offer and outcome in OFFER_OUTCOMES else None,
        reasons=reasons,
        hints=hints,
        comment=comment,
    )


def _audit(
    session: AsyncSession,
    row: CreditDecision,
    actor: AuditActor,
    action: str,
    user_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> None:
    """Что решили и по каким правилам — в журнал вместе с решением."""
    offer = None
    if row.offer_amount is not None:
        offer = {
            "product_slug": row.offer_product_slug,
            "amount": row.offer_amount,
            "term_months": row.offer_term_months,
            "rate": row.offer_rate,
        }
    audit.stage(
        session,
        AuditEntry(
            actor=actor,
            action=action,
            entity_type="application",
            entity_id=str(row.application_id),
            actor_user_id=user_id,
            actor_role="manager" if user_id else None,
            reason=reason or "; ".join(item["text"] for item in row.reasons),
            data={
                "decision_id": row.id,
                "outcome": row.outcome,
                "policy_version": row.policy_version,
                "policy_hash": row.policy_hash,
                "scoring_result_id": row.scoring_result_id,
                "offer": offer,
            },
        ),
    )


def decide_automatically(
    session: AsyncSession,
    application_id: uuid.UUID,
    product: CreditProductData,
    amount: int,
    term: int,
    card: ScoreCard,
    facts: DecisionFacts,
    scoring_result_id: uuid.UUID,
) -> tuple[CreditDecision, Decision]:
    """Решение по кредитной политике. Сохраняет его сценарий заявки вместе со сменой статуса."""
    decision = decide(active_policy(), product, amount, term, card, facts)
    row = _row(
        application_id,
        origin=DecisionOrigin.AUTO,
        outcome=decision.outcome,
        requested=(product.slug, amount, term),
        # У ручной проверки в полях предложения — подсказка менеджеру: что предложила бы политика
        offer=decision.offer or decision.proposal,
        offer_product_id=product.id,
        reasons=[vars(reason) for reason in decision.reasons],
        hints=list(decision.hints),
        scoring_result_id=scoring_result_id,
    )
    repository.add(session, row)
    _audit(session, row, AuditActor.SYSTEM, "decision.auto")
    return row, decision


def record_manual(
    session: AsyncSession,
    application_id: uuid.UUID,
    *,
    outcome: DecisionOutcome,
    requested: tuple[str | None, int | None, int | None],
    offer: Offer | None,
    offer_product_id: uuid.UUID | None,
    decided_by_id: uuid.UUID,
    comment: str,
    hints: list[str] | None = None,
) -> CreditDecision:
    row = _row(
        application_id,
        origin=DecisionOrigin.MANUAL,
        outcome=outcome,
        requested=requested,
        offer=offer,
        offer_product_id=offer_product_id,
        reasons=[{"code": "manager", "text": comment}],
        hints=hints,
        decided_by_id=decided_by_id,
        comment=comment,
    )
    repository.add(session, row)
    _audit(session, row, AuditActor.BANK, "decision.manual", decided_by_id, comment)
    return row


async def list_for_application(session: AsyncSession, application_id: uuid.UUID) -> list[CreditDecision]:
    return await repository.list_for_application(session, application_id)


async def latest(session: AsyncSession, application_id: uuid.UUID) -> CreditDecision | None:
    return await repository.latest(session, application_id)


async def latest_offer(session: AsyncSession, application_id: uuid.UUID) -> CreditDecision:
    """Последнее предложение банка по заявке — его условия идут в договор."""
    rows = await repository.list_for_application(session, application_id)
    return next(row for row in reversed(rows) if row.outcome in OFFER_OUTCOMES)


async def save_explanation(session: AsyncSession, decision_id: uuid.UUID, text: str) -> None:
    """Сохранить пересказ решения от ИИ-модели: следующий раз модель не нужна."""
    row = await repository.get(session, decision_id)
    if row is not None:
        row.explanation, row.explained_at = text, datetime.now(UTC)
        await session.commit()
