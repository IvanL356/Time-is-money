from enum import StrEnum


class DecisionOrigin(StrEnum):
    AUTO = "auto"  # кредитная логика конвейера
    MANUAL = "manual"  # менеджер банка после ручной проверки


class DecisionOutcome(StrEnum):
    """Исход кредитного рассмотрения — не бинарный, как и требует кейс."""

    APPROVED = "approved"  # предложение на запрошенных условиях
    APPROVED_WITH_CHANGES = "approved_with_changes"  # другая сумма, срок или продукт
    MANUAL_REVIEW = "manual_review"  # пограничный случай — решает человек
    NEEDS_INFO = "needs_info"  # для оценки не хватает сведений
    REJECTED = "rejected"


# Исходы с предложением: у них обязательно есть сумма, срок и ставка
OFFER_OUTCOMES = frozenset({DecisionOutcome.APPROVED, DecisionOutcome.APPROVED_WITH_CHANGES})
