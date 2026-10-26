"""Требования продуктов к заёмщику: что не подходит и что подходит — простым языком.

Правила прозрачные: каждое объяснение — это одно конкретное требование продукта и значение
компании, без «чёрного ящика». Шансы одобрения считает отдельный оценщик (CreditScorer).
"""

from app.modules.catalog.domain.constants import PURPOSE_TITLES
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.domain.constants import LegalForm
from app.modules.companies.domain.values import CompanyProfile
from app.modules.recommendations.domain.finance import format_rub
from app.modules.recommendations.domain.values import LoanRequest

LEGAL_FORM_LABELS = {LegalForm.IP: "ИП", LegalForm.OOO: "ООО", LegalForm.AO: "АО"}


def check_eligibility(product: CreditProductData, company: CompanyProfile, loan: LoanRequest) -> list[str]:
    """Жёсткие требования продукта. Пустой список — продукт доступен."""
    problems = []
    if not product.min_amount <= loan.amount <= product.max_amount:
        problems.append(
            f"Сумма должна быть от {format_rub(product.min_amount)} до {format_rub(product.max_amount)}"
        )
    if not product.min_term_months <= loan.term_months <= product.max_term_months:
        problems.append(f"Срок должен быть от {product.min_term_months} до {product.max_term_months} мес.")
    if loan.purpose not in product.purposes:
        problems.append("Продукт не подходит под эту цель кредита")
    if company.legal_form not in product.legal_forms:
        problems.append(f"Недоступен для {LEGAL_FORM_LABELS[company.legal_form]}")
    if company.annual_revenue < product.min_annual_revenue:
        problems.append(f"Нужна годовая выручка от {format_rub(product.min_annual_revenue)}")
    age = company.business_age_months
    if age is not None and age < product.min_business_age_months:
        problems.append(
            f"Нужен стаж бизнеса от {product.min_business_age_months} мес. — у компании {age} мес."
        )
    if product.requires_collateral and not loan.has_collateral:
        problems.append("Требуется залог")
    return problems


def explain_fit(
    product: CreditProductData, company: CompanyProfile, loan: LoanRequest
) -> tuple[list[str], list[str]]:
    """Почему доступный продукт подходит (причины) и что стоит знать (предупреждения)."""
    reasons = [
        f"Подходит для цели «{PURPOSE_TITLES[loan.purpose]}»",
        f"Сумма и срок в пределах продукта: до {format_rub(product.max_amount)} "
        f"на срок до {product.max_term_months} мес.",
    ]
    warnings = []
    if product.min_annual_revenue:
        reasons.append(
            f"Выручка {format_rub(company.annual_revenue)} в год — выше требования "
            f"{format_rub(product.min_annual_revenue)}"
        )
    if company.revenue_source == "declared":
        warnings.append("Выручка указана со слов клиента — банк сверит её с данными ФНС")
    if product.min_business_age_months:
        if company.business_age_months is None:
            warnings.append("Стаж бизнеса неизвестен — банк проверит его по ЕГРЮЛ/ЕГРИП")
        else:
            reasons.append(
                f"Стаж {company.business_age_months} мес. — требование "
                f"от {product.min_business_age_months} мес."
            )
    if product.decision_days > 3:
        warnings.append(f"Решение по продукту — до {product.decision_days} дней: проверок больше")
    return reasons, warnings
