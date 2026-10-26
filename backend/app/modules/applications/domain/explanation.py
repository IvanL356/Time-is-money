"""Пересказ решения банка простым языком — по шаблону, без ИИ.

Это основной вариант: ИИ по умолчанию выключен (EXPLAINER_BACKEND=template), а когда включён,
шаблон — запасной ответ, если модель не ответила. Текст строится только из полей решения:
ничего, чего нет в решении, он не добавляет.
"""

from app.core.money import format_rate, format_rub
from app.modules.applications.domain.values import DecisionView
from app.modules.decisions.domain.constants import DecisionOrigin, DecisionOutcome


def _sentence(items: list[str]) -> str:
    return "; ".join(item.rstrip(".") for item in items)


def template_explanation(decision: DecisionView) -> str:
    parts = []
    if decision.origin == DecisionOrigin.MANUAL and decision.comment:
        parts.append(f"Решение принял менеджер банка: «{decision.comment.rstrip('.')}».")
    offer = decision.offer
    if decision.outcome in (DecisionOutcome.APPROVED, DecisionOutcome.APPROVED_WITH_CHANGES) and offer:
        product = offer.product.name or offer.product.slug
        terms = (
            f"«{product}»: {format_rub(offer.amount)} на {offer.term_months} мес. "
            f"под {format_rate(offer.rate)} годовых, платёж — {format_rub(offer.monthly_payment)} в месяц"
        )
        if decision.outcome == DecisionOutcome.APPROVED:
            parts.append(f"Банк предварительно одобрил кредит {terms}.")
            positive = [
                f"{factor.explanation} ({factor.value_text})"
                for factor in (decision.risk.factors if decision.risk else [])
                if factor.impact == "positive"
            ][:3]
            if positive:
                parts.append(f"Что повлияло на решение: {_sentence(positive)}.")
        else:
            parts.append(f"Банк готов выдать кредит, но на других условиях — {terms}.")
            if offer.changes:
                parts.append(f"Что изменилось: {_sentence(offer.changes)}.")
            if decision.origin == DecisionOrigin.AUTO and decision.reasons:
                parts.append(f"Почему: {_sentence([reason.text for reason in decision.reasons])}.")
            parts.append("Если условия не подходят, можно попросить менеджера пересмотреть решение.")
        if offer.valid_until:
            parts.append(f"Предложение действует до {offer.valid_until:%d.%m.%Y} — примите его в кабинете.")
    elif decision.outcome == DecisionOutcome.REJECTED:
        parts.append("Сейчас банк не может выдать кредит по этой заявке.")
        if decision.origin == DecisionOrigin.AUTO and decision.reasons:
            parts.append(f"Причины: {_sentence([reason.text for reason in decision.reasons])}.")
        parts.append("Новую заявку можно подать, когда показатели изменятся.")
    if decision.hints:
        parts.append(f"Что поможет повысить шансы: {_sentence(decision.hints)}.")
    return " ".join(parts)
