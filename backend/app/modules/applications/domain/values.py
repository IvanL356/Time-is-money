"""Как заявку видит клиент: статус простым языком, что делать дальше, что исправить, история.

Всё, что нужно интерфейсу, приходит готовым — фронтенду не нужно знать правила банка."""

import uuid

from pydantic import Field

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.applications.domain.constants import Action, Actor, ApplicationStatus, Party, Stage
from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.decisions.domain.constants import DecisionOrigin, DecisionOutcome


class IssueView(CustomModel):
    code: str
    field: str | None = Field(description="Что исправить; null — к заявке в целом")
    message: str


class StatusView(CustomModel):
    code: ApplicationStatus
    title: str
    description: str = Field(description="Что сейчас происходит с заявкой")
    next_step: str = Field(description="Что делать клиенту")
    stage: Stage
    stage_title: str
    waiting_for: Party = Field(description="От кого зависит следующий шаг")
    is_final: bool


class StageView(CustomModel):
    stage: Stage
    title: str
    state: str = Field(
        description="done — пройден, current — сейчас здесь, todo — впереди, skipped — не дошли"
    )


class ProductView(CustomModel):
    slug: str
    name: str | None


class EstimateView(CustomModel):
    rate_from: float
    rate_to: float
    monthly_payment_from: int
    monthly_payment_to: int


class NextStepView(CustomModel):
    code: str = Field(description="send, answer, review, offer, documents, sign, disburse")
    title: str
    description: str
    waiting_for: Party = Field(description="Кто действует на этом шаге")
    expected: str | None = Field(description="Сколько это обычно занимает")
    deadline: UtcDatetime | None = Field(description="До какого времени нужно действие — у текущего шага")
    current: bool


class ChecklistView(CustomModel):
    ready: bool = Field(description="Можно ли отправить заявку (или отправить снова после уточнений)")
    issues: list[IssueView]


class InfoRequestView(CustomModel):
    requested_at: UtcDatetime
    deadline: UtcDatetime | None
    comment: str | None
    items: list[IssueView] = Field(description="Что банк просит дополнить")


class EventView(CustomModel):
    id: int
    at: UtcDatetime
    action: Action
    action_title: str
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    to_title: str
    actor: Actor
    actor_title: str = Field(description="Кто: собственник, бухгалтер, банк (автоматически)…")
    comment: str | None


class DocumentView(CustomModel):
    id: uuid.UUID
    kind: str
    kind_title: str
    origin: str = Field(description="client — загрузил клиент, bank — сформировал банк")
    title: str
    file_name: str
    content_type: str
    size_bytes: int
    sha256: str = Field(description="Хеш содержимого — его передают при подписании")
    signed_at: UtcDatetime | None
    created_at: UtcDatetime


class OfferView(CustomModel):
    product: ProductView
    amount: int
    term_months: int
    rate: float = Field(description="% годовых")
    monthly_payment: int = Field(description="Ежемесячный аннуитетный платёж, ₽")
    valid_until: UtcDatetime | None = Field(description="До какого времени действует предложение")
    changes: list[str] = Field(description="Чем отличается от запрошенного; пусто — как просили")


class ReasonView(CustomModel):
    code: str
    text: str


class FactorView(CustomModel):
    code: str
    title: str
    value_text: str = Field(description="Значение для людей: «90 мес.», «нет данных»")
    points: int = Field(description="Вклад в балл: плюс — повышает оценку, минус — снижает")
    impact: str = Field(description="positive, negative, neutral")
    explanation: str
    hint: str | None = Field(description="Что сделать, чтобы фактор не снижал оценку")


class RiskView(CustomModel):
    score: int
    grade: str = Field(description="Класс риска: A — минимальный … E — высокий")
    is_partial: bool = Field(description="Оценка по неполным данным: какой-то источник не ответил")
    ruleset_version: str
    ruleset_hash: str
    factors: list[FactorView] = Field(description="Сначала самые весомые")


class DecisionView(CustomModel):
    outcome: DecisionOutcome
    outcome_title: str
    origin: DecisionOrigin = Field(description="auto — кредитная логика, manual — менеджер банка")
    origin_title: str
    decided_at: UtcDatetime
    comment: str | None = Field(description="Комментарий менеджера к ручному решению")
    offer: OfferView | None = Field(description="Условия банка — для предодобрения")
    reasons: list[ReasonView] = Field(description="Почему такое решение — простым языком")
    hints: list[str] = Field(description="Что улучшить, чтобы повысить шансы")
    risk: RiskView | None = Field(description="Оценка риска и вклад каждого фактора")


class ExplanationView(CustomModel):
    decision_id: uuid.UUID
    text: str = Field(description="Пересказ решения простым языком — дополняет, а не заменяет решение")
    source: str = Field(description="template — по шаблону, model — ИИ-модель")
    fallback: bool = Field(description="ИИ включён, но не ответил — показан шаблонный пересказ")
    generated_at: UtcDatetime


class Collateral(CustomModel):
    type: str | None = Field(default=None, max_length=100, examples=["Недвижимость"])
    description: str | None = Field(default=None, max_length=2000, examples=["Склад 600 м², Казань"])
    value: int | None = Field(default=None, ge=0, description="Оценочная стоимость, ₽")


class Contact(CustomModel):
    full_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    position: str | None = Field(default=None, max_length=255)


class Details(CustomModel):
    """Остальные поля формы заявки."""

    collateral: Collateral | None = None
    contact: Contact | None = Field(default=None, description="Кто отвечает за заявку в компании")
    comment: str | None = Field(default=None, max_length=4000, description="Комментарий для банка")


class ApplicationSummary(CustomModel):
    id: uuid.UUID
    number: str
    company_id: uuid.UUID
    status: StatusView
    product: ProductView | None
    amount: int | None
    term_months: int | None
    purpose: CreditPurpose | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ApplicationView(ApplicationSummary):
    company_name: str
    purpose_title: str | None
    purpose_details: str | None
    has_collateral: bool
    details: Details
    version: int = Field(description="Версия заявки — для If-Match: так двое не перезапишут друг друга")
    expires_at: UtcDatetime | None = Field(description="До какого времени нужно действие клиента")
    submitted_at: UtcDatetime | None
    progress: list[StageView]
    next_steps: list[NextStepView] = Field(description="Что дальше: текущий шаг и оставшийся путь до выдачи")
    actions: list[str] = Field(description="Что текущий пользователь может сделать сейчас")
    checklist: ChecklistView | None = Field(description="Для черновика и уточнений: что ещё заполнить")
    info_request: InfoRequestView | None = Field(description="Что просит банк — в статусе «Нужны уточнения»")
    estimate: EstimateView | None = Field(description="Ориентировочный платёж по ставкам продукта")
    decision: DecisionView | None = Field(description="Решение банка: предложение или отказ с причинами")
    documents: list[DocumentView]
    history: list[EventView]
