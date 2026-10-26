"""Кредитная логика: что предложить клиенту по итогам скоринга — отдельно от оценки риска.

Один и тот же класс риска даёт разные условия для разных продуктов: ставка — позиция в диапазоне
продукта, сумма ограничена долей выручки и долговой нагрузкой с новым платежом. Порядок проверок
и все пороги — в конфигурации (config/rules/credit-policy-*.toml).
"""

from dataclasses import dataclass, field
from typing import Any

from app.core.money import annuity_payment, format_rub
from app.modules.catalog.domain.values import CreditProductData
from app.modules.decisions.domain.constants import DecisionOutcome
from app.modules.scoring.domain.model import ScoreCard


@dataclass(frozen=True)
class GradeTerms:
    rate_position: float
    revenue_share: float
    max_debt_burden: float


@dataclass(frozen=True)
class Policy:
    version: str
    sha256: str
    title: str
    offer_valid_days: int
    amount_step: int
    min_share_of_request: float
    max_hints: int
    stop_registry_statuses: frozenset[str]
    stop_current_overdue_days: int
    stop_tax_arrears: int
    stop_unreliable_info: bool
    reject_grades: frozenset[str]
    manual_grades: frozenset[str]
    manual_max_auto_amount: int
    manual_debt_discrepancy_pct: float
    manual_partial_grades: frozenset[str]
    request_statements_on_partial: bool
    grades: dict[str, GradeTerms]
    approval_chance: dict[str, float]  # шанс одобрения по классу риска — для подбора до заявки
    texts: dict[str, str]


def parse_policy(data: dict[str, Any], sha256: str) -> Policy:
    stop, manual = data["stop_factors"], data["manual_review"]
    return Policy(
        version=data["version"],
        sha256=sha256,
        title=data["title"],
        offer_valid_days=int(data["offer_valid_days"]),
        amount_step=int(data["amount_step"]),
        min_share_of_request=float(data["min_share_of_request"]),
        max_hints=int(data["max_hints"]),
        stop_registry_statuses=frozenset(stop["registry_statuses"]),
        stop_current_overdue_days=int(stop["current_overdue_days"]),
        stop_tax_arrears=int(stop["tax_arrears"]),
        stop_unreliable_info=bool(stop["unreliable_info"]),
        reject_grades=frozenset(stop["reject_grades"]),
        manual_grades=frozenset(manual["grades"]),
        manual_max_auto_amount=int(manual["max_auto_amount"]),
        manual_debt_discrepancy_pct=float(manual["debt_discrepancy_pct"]),
        manual_partial_grades=frozenset(manual["partial_data_grades"]),
        request_statements_on_partial=bool(data["request_info"]["partial_data_statements"]),
        grades={grade: GradeTerms(**terms) for grade, terms in data["grades"].items()},
        approval_chance={grade: float(chance) for grade, chance in data["approval_chance"].items()},
        texts=dict(data["texts"]),
    )


@dataclass(frozen=True)
class DecisionFacts:
    """Что кредитная логика знает помимо оценки риска: результаты проверок и параметры бизнеса."""

    registry_status: str | None  # None — реестр не ответил
    registry_status_title: str | None
    current_overdue_days: int | None
    tax_arrears: int | None
    unreliable_info: bool
    debt_discrepancy_pct: float | None
    has_financial_statements: bool
    annual_revenue: int
    monthly_revenue: float
    existing_monthly_payment: int


@dataclass(frozen=True)
class Offer:
    product_slug: str
    amount: int
    term_months: int
    rate: float
    monthly_payment: int


@dataclass(frozen=True)
class Reason:
    code: str
    text: str


@dataclass(frozen=True)
class Decision:
    outcome: DecisionOutcome
    offer: Offer | None
    reasons: tuple[Reason, ...]
    hints: tuple[str, ...]
    proposal: Offer | None = None  # для ручной проверки: что предложила бы политика
    info_items: tuple[dict, ...] = field(default_factory=tuple)  # для «нужны уточнения»


def _max_amount(payment: float, rate: float, term: int) -> int:
    """Какую сумму можно обслуживать таким платежом (обратный аннуитет)."""
    if payment <= 0:
        return 0
    monthly = rate / 12 / 100
    return int(payment * term if monthly == 0 else payment * (1 - (1 + monthly) ** -term) / monthly)


@dataclass(frozen=True)
class Affordability:
    """Сколько бизнес может взять при этом классе риска: ставка и два предела суммы."""

    rate: float
    by_revenue: int  # доля годовой выручки
    by_payment: int  # такой платёж вместе с текущими долгами — в пределах долговой нагрузки

    @property
    def amount(self) -> int:
        return min(self.by_revenue, self.by_payment)


def affordability(
    policy: Policy,
    grade: str,
    rate_from: float,
    rate_to: float,
    *,
    annual_revenue: int,
    monthly_revenue: float,
    existing_payment: int,
    term: int,
) -> Affordability:
    """Лимиты класса риска — и для решения по заявке, и для подбора продуктов до неё."""
    terms = policy.grades.get(grade, policy.grades["D"])
    rate = round(rate_from + (rate_to - rate_from) * terms.rate_position, 2)
    free_payment = monthly_revenue * terms.max_debt_burden - existing_payment
    return Affordability(
        rate, int(annual_revenue * terms.revenue_share), _max_amount(free_payment, rate, term)
    )


@dataclass(frozen=True)
class _Limits:
    rate: float
    by_revenue: int
    by_payment: int
    amount: int


def _limits(
    policy: Policy, product: CreditProductData, facts: DecisionFacts, grade: str, term: int
) -> _Limits:
    limits = affordability(
        policy,
        grade,
        product.rate_from,
        product.rate_to,
        annual_revenue=facts.annual_revenue,
        monthly_revenue=facts.monthly_revenue,
        existing_payment=facts.existing_monthly_payment,
        term=term,
    )
    return _Limits(limits.rate, limits.by_revenue, limits.by_payment, min(product.max_amount, limits.amount))


def _offer(product: CreditProductData, amount: int, term: int, rate: float) -> Offer:
    return Offer(product.slug, amount, term, rate, annuity_payment(amount, rate, term))


def _hints(policy: Policy, card: ScoreCard, *first: str) -> tuple[str, ...]:
    """Что улучшить: начиная с самых весомых факторов, не больше max_hints."""
    hints = [*first, *(factor.hint for factor in card.negative() if factor.hint)]
    return tuple(hints[: policy.max_hints])


def _positive_reasons(card: ScoreCard) -> list[Reason]:
    return [Reason(f"factor_{f.code}", f"{f.explanation} ({f.value_text})") for f in card.positive()[:3]]


def propose(
    policy: Policy, product: CreditProductData, amount: int, term: int, card: ScoreCard, facts: DecisionFacts
) -> Decision:
    """Условия по лимитам класса риска: как просили, дольше, меньше — или отказ «слишком много»."""
    grade = card.grade.value if card.grade.value in policy.grades else "D"
    limits = _limits(policy, product, facts, grade, term)

    def payment_share(offer: Offer) -> int:
        if not facts.monthly_revenue:
            return 0
        return round((offer.monthly_payment + facts.existing_monthly_payment) / facts.monthly_revenue * 100)

    if amount <= limits.amount:
        offer = _offer(product, amount, term, limits.rate)
        reasons = [
            *_positive_reasons(card),
            Reason(
                "affordable",
                f"Платежи по всем долгам с новым кредитом — {payment_share(offer)}% выручки в месяц",
            ),
        ]
        return Decision(DecisionOutcome.APPROVED, offer, tuple(reasons), _hints(policy, card))

    # Сумма по выручке проходит, не хватает платёжеспособности — пробуем срок дольше
    if amount <= min(product.max_amount, limits.by_revenue):
        for longer in range(term + 1, product.max_term_months + 1):
            if amount <= _limits(policy, product, facts, grade, longer).amount:
                offer = _offer(product, amount, longer, limits.rate)
                reason = Reason(
                    "term_extended",
                    f"Срок увеличен с {term} до {longer} мес.: так ежемесячный платёж — "
                    f"{format_rub(offer.monthly_payment)} — по силам бизнесу",
                )
                return Decision(DecisionOutcome.APPROVED_WITH_CHANGES, offer, (reason,), _hints(policy, card))

    reduced = limits.amount // policy.amount_step * policy.amount_step
    if reduced >= product.min_amount and reduced >= amount * policy.min_share_of_request:
        offer = _offer(product, reduced, term, limits.rate)
        why = (
            f"предел — {round(policy.grades[grade].revenue_share * 100)}% годовой выручки"
            if limits.amount == limits.by_revenue
            else "больший платёж бизнесу не по силам при текущих долгах"
        )
        reason = Reason(
            "amount_reduced", f"Сумма уменьшена с {format_rub(amount)} до {format_rub(reduced)}: {why}"
        )
        return Decision(DecisionOutcome.APPROVED_WITH_CHANGES, offer, (reason,), _hints(policy, card))

    hint = (
        f"Подайте заявку на сумму до {format_rub(reduced)} — её бизнес сможет обслуживать"
        if reduced >= product.min_amount
        else "Выберите продукт с меньшей минимальной суммой или подайте заявку, когда выручка вырастет"
    )
    return Decision(
        DecisionOutcome.REJECTED,
        None,
        (Reason("too_large", policy.texts["too_large"]),),
        _hints(policy, card, hint),
    )


def decide(
    policy: Policy, product: CreditProductData, amount: int, term: int, card: ScoreCard, facts: DecisionFacts
) -> Decision:
    """Исход: стоп-факторы → нехватка сведений → ручная проверка → класс риска → лимиты."""
    texts = policy.texts
    stops = []
    if facts.registry_status in policy.stop_registry_statuses:
        stops.append(
            Reason("registry_status", texts["registry_status"].format(status=facts.registry_status_title))
        )
    if (facts.current_overdue_days or 0) >= policy.stop_current_overdue_days:
        stops.append(
            Reason("current_overdue", texts["current_overdue"].format(days=facts.current_overdue_days))
        )
    if (facts.tax_arrears or 0) > policy.stop_tax_arrears:
        stops.append(Reason("tax_arrears", texts["tax_arrears"].format(amount=format_rub(facts.tax_arrears))))
    if policy.stop_unreliable_info and facts.unreliable_info:
        stops.append(Reason("unreliable_info", texts["unreliable_info"]))
    if stops:
        return Decision(DecisionOutcome.REJECTED, None, tuple(stops), _hints(policy, card))

    if card.is_partial and policy.request_statements_on_partial and not facts.has_financial_statements:
        item = {
            "code": "financial_statement",
            "field": "documents.financial_statement",
            "message": texts["need_statements"],
        }
        return Decision(
            DecisionOutcome.NEEDS_INFO,
            None,
            (Reason("need_statements", texts["need_statements"]),),
            (),
            info_items=(item,),
        )

    manual = []
    if card.grade.value in policy.manual_grades:
        manual.append(Reason("manual_grade", texts["manual_grade"]))
    if amount > policy.manual_max_auto_amount:
        manual.append(
            Reason(
                "manual_amount",
                texts["manual_amount"].format(limit=format_rub(policy.manual_max_auto_amount)),
            )
        )
    if (facts.debt_discrepancy_pct or 0) > policy.manual_debt_discrepancy_pct:
        manual.append(
            Reason(
                "manual_discrepancy",
                texts["manual_discrepancy"].format(pct=round(facts.debt_discrepancy_pct)),
            )
        )
    if card.is_partial and card.grade.value in policy.manual_partial_grades:
        manual.append(Reason("manual_partial", texts["manual_partial"]))
    if manual:
        proposal = propose(policy, product, amount, term, card, facts)
        return Decision(
            DecisionOutcome.MANUAL_REVIEW, None, tuple(manual), _hints(policy, card), proposal=proposal.offer
        )

    if card.grade.value in policy.reject_grades:
        return Decision(
            DecisionOutcome.REJECTED, None, (Reason("high_risk", texts["high_risk"]),), _hints(policy, card)
        )
    return propose(policy, product, amount, term, card, facts)
