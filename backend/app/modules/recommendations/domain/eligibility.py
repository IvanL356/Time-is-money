from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.domain.constants import LegalForm
from app.modules.recommendations.domain.finance import format_rub
from app.modules.recommendations.domain.values import Borrower, LoanRequest

LEGAL_FORM_LABELS = {LegalForm.IP: "ИП", LegalForm.OOO: "ООО", LegalForm.AO: "АО"}


def check_eligibility(
    product: CreditProductData, borrower: Borrower, loan: LoanRequest
) -> tuple[list[str], list[str]]:
    """Жёсткие требования продукта: (нарушения, непроверенное).

    Пустой список нарушений — продукт доступен. Если сведения о бизнесе неизвестно (гость не
    назвал), требование по нему не проверяется и уходит во второй список — его показывают
    предупреждением, а не отказом.
    """
    problems: list[str] = []
    unchecked: list[str] = []
    if not product.min_amount <= loan.amount <= product.max_amount:
        problems.append(
            f"Сумма должна быть от {format_rub(product.min_amount)} до {format_rub(product.max_amount)}"
        )
    if not product.min_term_months <= loan.term_months <= product.max_term_months:
        problems.append(f"Срок должен быть от {product.min_term_months} до {product.max_term_months} мес.")
    if loan.purpose not in product.purposes:
        problems.append("Продукт не подходит под эту цель кредита")
    if product.requires_collateral and not loan.has_collateral:
        problems.append("Требуется залог")

    if borrower.legal_form is None:
        unchecked.append("Форма бизнеса не указана — доступность для ИП/ООО не проверена")
    elif borrower.legal_form not in product.legal_forms:
        problems.append(f"Недоступен для {LEGAL_FORM_LABELS[borrower.legal_form]}")

    if borrower.annual_revenue is None:
        if product.min_annual_revenue:
            unchecked.append(f"Выручка неизвестна, а нужна от {format_rub(product.min_annual_revenue)} в год")
    elif borrower.annual_revenue < product.min_annual_revenue:
        problems.append(f"Нужна годовая выручка от {format_rub(product.min_annual_revenue)}")

    if borrower.business_age_months is None:
        if product.min_business_age_months:
            unchecked.append(f"Стаж бизнеса неизвестен, а нужен от {product.min_business_age_months} мес.")
    elif borrower.business_age_months < product.min_business_age_months:
        problems.append(f"Бизнес должен работать от {product.min_business_age_months} мес.")
    return problems, unchecked
