import uuid

from sqlalchemy import BigInteger, CheckConstraint, String, Text, false, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CatalogBase, JsonType, TimestampMixin, check_in, str_enum
from app.modules.catalog.domain.constants import ProductType


class CreditProduct(TimestampMixin, CatalogBase):
    """Каталог в БД catalog. Таблица уже существует и заполнена Data; бэкенд её только читает.
    Проверки — те же, что в docs/sql/catalog_schema.sql."""

    __tablename__ = "credit_products"
    __table_args__ = (
        CheckConstraint(check_in("product_type", ProductType), name="product_type_valid"),
        CheckConstraint("min_amount > 0 AND min_amount <= max_amount", name="amount_range"),
        CheckConstraint("min_term_months >= 1 AND min_term_months <= max_term_months", name="term_range"),
        CheckConstraint("rate_from >= 0 AND rate_from <= rate_to", name="rate_range"),
        CheckConstraint(
            "min_business_age_months >= 0 AND min_annual_revenue >= 0 AND decision_days >= 0",
            name="requirements",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    product_type: Mapped[ProductType] = mapped_column(str_enum(ProductType))
    description: Mapped[str] = mapped_column(Text)

    min_amount: Mapped[int] = mapped_column(BigInteger)
    max_amount: Mapped[int] = mapped_column(BigInteger)
    min_term_months: Mapped[int]
    max_term_months: Mapped[int]
    rate_from: Mapped[float]  # % годовых
    rate_to: Mapped[float]

    # Требования к заёмщику
    requires_collateral: Mapped[bool] = mapped_column(default=False, server_default=false())
    min_business_age_months: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    min_annual_revenue: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
    legal_forms: Mapped[list[str]] = mapped_column(JsonType)  # LegalForm values
    purposes: Mapped[list[str]] = mapped_column(JsonType)  # CreditPurpose values

    decision_days: Mapped[int] = mapped_column(default=1, server_default=text("1"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
