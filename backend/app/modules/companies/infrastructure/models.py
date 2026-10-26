import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import CoreBase, TimestampMixin, check_in, str_enum, utcnow
from app.modules.companies.domain.constants import COMPANY_LEGAL_FORMS, LegalForm, MemberRole

_LEGAL_FORMS = ", ".join(repr(legal_form.value) for legal_form in COMPANY_LEGAL_FORMS)


class Company(TimestampMixin, CoreBase):
    """Компания или ИП. Кто с ней работает и с какими правами — company_members
    (docs/DATABASE.md, раздел 3). Компания одна на ИНН: её не заведут дважды."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(f"legal_form IN ({_LEGAL_FORMS})", name="legal_form_valid"),
        CheckConstraint("trim(name) <> ''", name="name_not_empty"),
        CheckConstraint("trim(activity) <> ''", name="activity_not_empty"),
        # Длина номеров зависит от формы: ООО — ИНН 10 и ОГРН 13 цифр, ИП — 12 и 15.
        # Контрольные цифры проверяет domain/registry.py, база — только формат
        CheckConstraint(
            "inn IS NULL OR (legal_form = 'ooo' AND length(inn) = 10) "
            "OR (legal_form = 'ip' AND length(inn) = 12)",
            name="inn_length",
        ),
        CheckConstraint(
            "ogrn IS NULL OR (legal_form = 'ooo' AND length(ogrn) = 13) "
            "OR (legal_form = 'ip' AND length(ogrn) = 15)",
            name="ogrn_length",
        ),
        CheckConstraint("inn ~ '^[0-9]+$' AND ogrn ~ '^[0-9]+$'", name="registry_digits").ddl_if(
            dialect="postgresql"
        ),
        CheckConstraint(
            "inn NOT GLOB '*[^0-9]*' AND ogrn NOT GLOB '*[^0-9]*'", name="registry_digits"
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "employees_count >= 0 AND existing_debt >= 0 AND monthly_debt_payment >= 0",
            name="amounts_not_negative",
        ),
        CheckConstraint("declared_annual_revenue >= 0", name="declared_revenue_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    legal_form: Mapped[LegalForm] = mapped_column(str_enum(LegalForm))  # ИП или ООО
    name: Mapped[str] = mapped_column(String(255))  # название компании или имя ИП
    activity: Mapped[str] = mapped_column(String(255))  # вид деятельности своими словами
    # Реквизиты из реестра. Пусто — у компаний, заведённых до появления заявок
    inn: Mapped[str | None] = mapped_column(String(12), unique=True)
    ogrn: Mapped[str | None] = mapped_column(String(15))  # ОГРН у ООО, ОГРНИП у ИП
    registration_date: Mapped[date | None]  # дата регистрации — по ней считается стаж бизнеса
    okved: Mapped[str | None] = mapped_column(String(16))  # основной код ОКВЭД, например 56.10
    employees_count: Mapped[int | None]
    # Долговая нагрузка со слов клиента; фактическую покажет бюро кредитных историй
    existing_debt: Mapped[int | None] = mapped_column(BigInteger)  # остаток долга по кредитам и лизингу, ₽
    monthly_debt_payment: Mapped[int | None] = mapped_column(BigInteger)  # платежи по ним в месяц, ₽
    # Выручка за год со слов клиента (или из ФНС при заведении по ИНН) — пока нет помесячных данных
    declared_annual_revenue: Mapped[int | None] = mapped_column(BigInteger)


class CompanyMember(CoreBase):
    """Кто работает с компанией в кабинете и в какой роли. Доступ к компании — только участникам."""

    __tablename__ = "company_members"
    __table_args__ = (
        CheckConstraint(check_in("role", MemberRole), name="role_valid"),
        # Собственник всегда может подать заявку; остальным полномочие даёт собственник
        CheckConstraint("role <> 'owner' OR can_submit", name="owner_can_submit"),
        Index("company_members_user_id_idx", "user_id"),  # «мои компании»
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[MemberRole] = mapped_column(str_enum(MemberRole))
    can_submit: Mapped[bool] = mapped_column(default=False, server_default=false())  # полномочие на подачу
    position: Mapped[str | None] = mapped_column(String(255))  # должность: «Главный бухгалтер»
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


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
