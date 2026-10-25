"""Кредитный продукт, каким его видят другие модули (подбор, консультации)."""

import uuid

from app.core.schemas import CustomModel
from app.modules.catalog.domain.constants import CreditPurpose, ProductType
from app.modules.companies.domain.constants import LegalForm


class CreditProductData(CustomModel):
    id: uuid.UUID
    slug: str
    name: str
    product_type: ProductType
    description: str
    min_amount: int
    max_amount: int
    min_term_months: int
    max_term_months: int
    rate_from: float
    rate_to: float
    requires_collateral: bool
    min_business_age_months: int
    min_annual_revenue: int
    legal_forms: list[LegalForm]
    purposes: list[CreditPurpose]
    decision_days: int
