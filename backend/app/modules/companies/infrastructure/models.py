import uuid
from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, TimestampMixin, str_enum
from app.modules.companies.domain.constants import COMPANY_LEGAL_FORMS, LegalForm

_LEGAL_FORMS = ", ".join(repr(legal_form.value) for legal_form in COMPANY_LEGAL_FORMS)


class Company(TimestampMixin, CoreBase):
    """Компания кабинета. Владельца нет: вход гостевой, компании и их показатели ведёт Data
    (на локальной базе — демо-данные), API их только читает (docs/DATABASE.md, раздел 3)."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(f"legal_form IN ({_LEGAL_FORMS})", name="legal_form_valid"),
        CheckConstraint("trim(name) <> ''", name="name_not_empty"),
        CheckConstraint("trim(activity) <> ''", name="activity_not_empty"),
        CheckConstraint("trim(slug) <> ''", name="slug_not_empty"),
        CheckConstraint("business_age_months >= 0", name="business_age_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Короткий код компании, по нему её выбирает фронтенд: cafe, build, shop
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    legal_form: Mapped[LegalForm] = mapped_column(str_enum(LegalForm))  # ИП или ООО
    name: Mapped[str] = mapped_column(String(255))  # название компании или имя ИП
    activity: Mapped[str] = mapped_column(String(255))  # вид деятельности
    business_age_months: Mapped[int | None]  # сколько месяцев работает бизнес; None — неизвестно


class CompanyFinance(TimestampMixin, CoreBase):
    """Итоги компании за месяц: одна строка — один месяц. Заполняет Data."""

    __tablename__ = "company_finances"
    __table_args__ = (
        CheckConstraint("revenue >= 0", name="revenue_not_negative"),
        # Месяц хранится своим первым числом: 2026-09-01 — сентябрь 2026
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="month_first_day").ddl_if(dialect="postgresql"),
        CheckConstraint("strftime('%d', month) = '01'", name="month_first_day").ddl_if(dialect="sqlite"),
        Index("company_finances_month_idx", "month"),  # срез всех компаний за месяц
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[date] = mapped_column(primary_key=True)
    revenue: Mapped[int] = mapped_column(BigInteger)  # выручка за месяц, ₽
    profit: Mapped[int] = mapped_column(BigInteger)  # прибыль за месяц, ₽; убыток — отрицательная
    pmkm: Mapped[float | None]  # ПМкМ: изменение прибыли к прошлому месяцу, %
