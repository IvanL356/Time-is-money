"""Решение и оценка риска для экранов — общее для кабинета клиента и рабочего места банка."""

from app.core.money import format_rub
from app.modules.applications.domain.values import (
    DecisionView,
    FactorView,
    OfferView,
    ProductView,
    ReasonView,
    RiskView,
)
from app.modules.decisions.domain.constants import DecisionOrigin, DecisionOutcome
from app.modules.scoring.domain.model import ScoreCard

OUTCOME_TITLES = {
    DecisionOutcome.APPROVED: "Предодобрено на запрошенных условиях",
    DecisionOutcome.APPROVED_WITH_CHANGES: "Предодобрено на других условиях",
    DecisionOutcome.MANUAL_REVIEW: "Нужна проверка менеджером",
    DecisionOutcome.NEEDS_INFO: "Нужны уточнения",
    DecisionOutcome.REJECTED: "Отказ",
}
ORIGIN_TITLES = {
    DecisionOrigin.AUTO: "Автоматически по кредитной политике",
    DecisionOrigin.MANUAL: "Менеджер банка",
}


def risk_view(card: ScoreCard | None) -> RiskView | None:
    if card is None:
        return None
    factors = sorted(card.factors, key=lambda factor: -abs(factor.points))
    return RiskView(
        score=card.score,
        grade=card.grade,
        is_partial=card.is_partial,
        ruleset_version=card.ruleset_version,
        ruleset_hash=card.ruleset_hash,
        factors=[FactorView.model_validate(vars(factor)) for factor in factors],
    )


def _changes(decision, product_names: dict[str, str]) -> list[str]:
    changes = []
    if decision.requested_product_slug and decision.offer_product_slug != decision.requested_product_slug:
        offered = product_names.get(decision.offer_product_slug, decision.offer_product_slug)
        requested = product_names.get(decision.requested_product_slug, decision.requested_product_slug)
        changes.append(f"Продукт: «{offered}» вместо «{requested}»")
    if decision.requested_amount and decision.offer_amount != decision.requested_amount:
        changes.append(
            f"Сумма: {format_rub(decision.offer_amount)} вместо {format_rub(decision.requested_amount)}"
        )
    if decision.requested_term_months and decision.offer_term_months != decision.requested_term_months:
        changes.append(
            f"Срок: {decision.offer_term_months} мес. вместо {decision.requested_term_months} мес."
        )
    return changes


def offer_view(decision, product_names: dict[str, str]) -> OfferView | None:
    """Условия из строки решения (CreditDecision): у предодобрения — предложение клиенту,
    у ручной проверки — расчёт политики для менеджера."""
    if decision.offer_amount is None:
        return None
    slug = decision.offer_product_slug
    return OfferView(
        product=ProductView(slug=slug, name=product_names.get(slug)),
        amount=decision.offer_amount,
        term_months=decision.offer_term_months,
        rate=decision.offer_rate,
        monthly_payment=decision.offer_monthly_payment,
        valid_until=decision.offer_valid_until,
        changes=_changes(decision, product_names),
    )


def decision_fields(decision, card: ScoreCard | None, product_names: dict[str, str]) -> dict:
    """Поля DecisionView из строки решения — их же расширяет банковское представление."""
    return {
        "outcome": decision.outcome,
        "outcome_title": OUTCOME_TITLES[decision.outcome],
        "origin": decision.origin,
        "origin_title": ORIGIN_TITLES[decision.origin],
        "decided_at": decision.created_at,
        "comment": decision.comment,
        "offer": offer_view(decision, product_names),
        "reasons": [ReasonView(**reason) for reason in decision.reasons],
        "hints": decision.hints or [],
        "risk": risk_view(card),
    }


def decision_view(decision, card: ScoreCard | None, product_names: dict[str, str]) -> DecisionView:
    return DecisionView(**decision_fields(decision, card, product_names))
