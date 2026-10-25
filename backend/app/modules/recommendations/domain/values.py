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


class Borrower(CustomModel):
    """Кто берёт кредит: компания из базы или сведения, которые гость назвал ассистенту.
    None — сведение неизвестно: требование продукта по нему не проверяется, а попадает в warnings."""

    legal_form: LegalForm | None = None
    activity: str | None = None
    annual_revenue: int | None = None  # ₽ за год
    business_size: BusinessSize | None = None  # по годовой выручке
    business_age_months: int | None = None
    finances: list[FinanceMonth] = Field(default_factory=list)  # последние 6 месяцев
    recommended_strategy: Strategy | None = None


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
    legal_form: LegalForm | None
    activity: str | None
    annual_revenue: int | None  # по помесячным данным или со слов клиента
    business_size: BusinessSize | None  # по годовой выручке
    business_age_months: int | None
    finances: list[FinanceMonth]  # последние 6 месяцев; у гостя без компании — пусто
    recommended_strategy: Strategy | None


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
