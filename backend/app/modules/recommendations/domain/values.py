import uuid

from pydantic import Field

from app.core.schemas import CustomModel
from app.modules.catalog.domain.constants import CreditPurpose, ProductType
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.domain.constants import BusinessSize, LegalForm, Strategy
from app.modules.companies.domain.values import FinanceMonth


class LoanRequest(CustomModel):
    amount: int = Field(gt=0, examples=[3_000_000], description="Нужная сумма, ₽")
    term_months: int = Field(ge=1, le=360, examples=[24])
    purpose: CreditPurpose
    has_collateral: bool = Field(default=False, description="Есть ли залог (недвижимость, техника)")


class RecommendationItem(CustomModel):
    product: CreditProductData
    score: float = Field(description="Итоговый рейтинг 0..1 — по нему отсортирован список")
    approval_probability: float = Field(description="Оценка вероятности одобрения 0..1")
    estimated_rate: float = Field(description="Ожидаемая ставка, % годовых")
    monthly_payment: int = Field(description="Ориентировочный аннуитетный платёж, ₽")
    total_overpayment: int
    reasons: list[str] = Field(description="Почему продукт подходит — для объяснения в UI")
    warnings: list[str]


class RejectedProduct(CustomModel):
    product_id: uuid.UUID
    name: str
    reasons: list[str]


class RecommendationResult(CustomModel):
    request: LoanRequest
    scorer: str = Field(description="Какой движок посчитал скоринг")
    items: list[RecommendationItem]
    rejected: list[RejectedProduct]


# --- Контракт со скоринговой моделью (ML-команда, задача score) ------------------------


class CompanyFeatures(CustomModel):
    legal_form: LegalForm
    activity: str
    annual_revenue: int  # по помесячным данным
    business_size: BusinessSize  # по годовой выручке
    finances: list[FinanceMonth]  # последние 6 месяцев
    recommended_strategy: Strategy | None
    business_age_months: int | None = None  # стаж по дате регистрации; None — неизвестен
    existing_debt: int | None = None  # текущие кредиты и лизинг со слов клиента, ₽
    monthly_debt_payment: int | None = None  # платежи по ним в месяц, ₽


class ProductFeatures(CustomModel):
    product_id: uuid.UUID
    product_type: ProductType
    rate_from: float
    rate_to: float
    requires_collateral: bool


class ScoringRequest(CustomModel):
    company: CompanyFeatures
    loan: LoanRequest
    products: list[ProductFeatures]


class ProductScore(CustomModel):
    product_id: uuid.UUID
    approval_probability: float = Field(ge=0, le=1)
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ScoringResponse(CustomModel):
    scores: list[ProductScore]
