"""Как заявку видит банк: очередь ручной проверки, карточка со всеми сведениями и решение менеджера.

Клиентский ответ (values.ApplicationView) — без внутренней кухни банка; здесь — всё, на чём
основано решение: снимок профиля, ответы источников, оценка риска и предложение политики."""

import uuid
from enum import StrEnum

from pydantic import Field, computed_field

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.applications.domain.values import (
    DecisionView,
    Details,
    DocumentView,
    EventView,
    OfferView,
    ProductView,
    RiskView,
    StatusView,
)
from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.documents.domain.constants import DocumentKind
from app.modules.enrichment.domain.constants import ExternalSource, SourceStatus
from app.modules.recommendations.domain.strategy_limits import StrategyLimits


class StaffView(CustomModel):
    id: uuid.UUID
    full_name: str


class QueueItem(CustomModel):
    id: uuid.UUID
    number: str
    company_id: uuid.UUID
    company_name: str
    company_inn: str | None
    status: StatusView
    product: ProductView | None
    amount: int | None
    term_months: int | None
    submitted_at: UtcDatetime | None
    status_changed_at: UtcDatetime = Field(description="С какого времени заявка в текущем статусе")
    assignee: StaffView | None = Field(description="Менеджер, который ведёт заявку")
    score: int | None
    grade: str | None
    review_reason: str | None = Field(description="Почему заявка у менеджера")
    version: int


class QueueRow(QueueItem):
    """Строка очереди: те же значения ещё и под именами, которые читает фронтенд (в карточке
    заявки risk — подробная оценка, поэтому только здесь)."""

    @computed_field(description="То же, что grade")
    @property
    def risk(self) -> str | None:
        return self.grade

    @computed_field(description="То же, что status.title")
    @property
    def status_title(self) -> str:
        return self.status.title


class SourceView(CustomModel):
    source: ExternalSource
    title: str
    status: SourceStatus
    attempts: int
    latency_ms: int | None
    fetched_at: UtcDatetime
    data: dict | None = Field(description="Нормализованный ответ источника")
    error: str | None


class DecisionRecord(DecisionView):
    id: uuid.UUID
    policy_version: str | None = Field(description="Версия кредитной политики — у автоматического решения")
    policy_hash: str | None
    decided_by: StaffView | None
    requested_product_slug: str | None
    requested_amount: int | None
    requested_term_months: int | None


class BankEventView(EventView):
    reason_code: str | None
    payload: dict | None
    actor_name: str | None = Field(description="Кто выполнил действие — для сотрудников и клиентов")


class BankApplicationView(QueueItem):
    purpose: CreditPurpose | None
    purpose_title: str | None
    purpose_details: str | None
    has_collateral: bool
    details: Details
    company: dict | None = Field(description="Снимок профиля компании на момент отправки")
    sources: list[SourceView] = Field(description="Ответы ЕГРЮЛ/ЕГРИП, ФНС, БКИ — последние по каждому")
    risk: RiskView | None
    proposal: OfferView | None = Field(
        description="Что предложила бы кредитная политика — подсказка менеджеру на ручной проверке"
    )
    strategy_limits: StrategyLimits | None = Field(
        description="Лимиты по стратегиям (экспресс, оборотный, инвестиционный) по снимку профиля"
    )
    decisions: list[DecisionRecord] = Field(description="Все решения по заявке, новые сверху")
    documents: list[DocumentView]
    history: list[BankEventView]
    actions: list[str] = Field(
        description="Что текущий сотрудник может сделать: take, approve, approve_with_changes, "
        "reject, request_info"
    )


class ManualOutcome(StrEnum):
    APPROVE = "approve"  # на запрошенных условиях
    APPROVE_WITH_CHANGES = "approve_with_changes"  # другая сумма, срок или продукт
    REJECT = "reject"
    REQUEST_INFO = "request_info"


class OfferTerms(CustomModel):
    product_slug: str | None = Field(default=None, description="Пусто — продукт из заявки")
    amount: int | None = Field(default=None, gt=0, description="Пусто — сумма из заявки")
    term_months: int | None = Field(default=None, ge=1, le=360, description="Пусто — срок из заявки")
    rate: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="% годовых. Пусто — ставка из расчёта политики, а без него — верхняя граница продукта",
    )


class InfoItem(CustomModel):
    document: DocumentKind | None = Field(
        default=None, description="Какой документ нужен; пусто — вопрос без документа"
    )
    message: str = Field(min_length=3, max_length=500, description="Что дополнить — увидит клиент")


class ManualDecision(CustomModel):
    outcome: ManualOutcome
    comment: str = Field(min_length=10, max_length=4000, description="Обоснование решения — увидит клиент")
    offer: OfferTerms | None = Field(
        default=None,
        description="Условия: для approve — только ставка; для approve_with_changes пусто — расчёт "
        "кредитной политики (proposal)",
    )
    hints: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Что улучшить клиенту; пусто — подсказки автоматической оценки",
    )
    items: list[InfoItem] = Field(
        default_factory=list,
        max_length=10,
        description="Для request_info: что дополнить; пусто — один пункт с текстом обоснования",
    )


class RulesView(CustomModel):
    kind: str = Field(description="scoring — оценка риска, credit_policy — кредитная политика")
    version: str
    title: str
    sha256: str
    content: str = Field(description="Текст файла правил (TOML) — ровно то, что применяется")
