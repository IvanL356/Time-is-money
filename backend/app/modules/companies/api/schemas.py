import uuid

from pydantic import Field

from app.core.schemas import CustomModel, UtcDatetime
from app.modules.companies.domain.constants import LegalForm
from app.modules.companies.domain.values import FinanceSummary


class CompanyRead(CustomModel):
    id: uuid.UUID
    slug: str = Field(description="Код компании во фронтенде: cafe, build, shop")
    legal_form: LegalForm = Field(description="ip — ИП, ooo — ООО")
    name: str
    activity: str
    business_age_months: int | None = Field(description="Стаж бизнеса, мес.; null — неизвестен")
    created_at: UtcDatetime


class CompanyFinances(FinanceSummary):
    """Выручка, прибыль и ПМкМ за 6 месяцев и стратегия по ПМкМ."""
