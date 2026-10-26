"""Проверки заявки — два уровня, как в процессе банка (docs/process.md, раздел 7).

1. **Проверка формы** — до отправки. Всё, что клиент может исправить сам и сразу: выбран ли
   продукт, заполнены ли сумма, срок и цель, подходят ли они продукту, есть ли ИНН. Пока есть
   ошибки, заявку не отправить — интерфейс подсвечивает поля и объясняет, что не так.
2. **Проверка полноты банком** — после отправки, на шаге «Проверка данных». Сведения, которые
   нужны банку для этого продукта и суммы: описание залога, отчётность, выручка. Не хватает —
   заявка уходит в «Нужны уточнения» со списком, клиент дополняет её в кабинете.

Чистые функции: на вход — данные заявки, продукт и профиль компании, на выход — список проблем.
"""

from dataclasses import dataclass, field

from app.modules.catalog.domain.constants import PURPOSE_TITLES, CreditPurpose, ProductType
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.domain.values import CompanyProfile
from app.modules.documents.domain.constants import DocumentKind

LEGAL_FORM_LABELS = {"ip": "ИП", "ooo": "ООО", "ao": "АО"}

# С какой суммы банку нужна бухгалтерская отчётность — и для каких продуктов всегда
STATEMENTS_FROM_AMOUNT = 10_000_000
STATEMENTS_PRODUCT_TYPES = frozenset({ProductType.INVESTMENT, ProductType.GOVERNMENT_PROGRAM})


def rub(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


@dataclass(frozen=True)
class Issue:
    code: str  # машинный код: по нему фронтенд выбирает подсказку, а банк — ведёт статистику
    field: str | None  # какое поле исправить: amount, details.collateral, documents.financial_statement…
    message: str  # что сделать — простым языком


@dataclass(frozen=True)
class Draft:
    """Что ввёл клиент. В черновике любое поле может быть пустым."""

    product_slug: str | None = None
    amount: int | None = None
    term_months: int | None = None
    purpose: CreditPurpose | None = None
    purpose_details: str | None = None
    has_collateral: bool = False
    details: dict = field(default_factory=dict)


def form_issues(draft: Draft, product: CreditProductData | None, company: CompanyProfile) -> list[Issue]:
    """Проверка формы: пустой список — заявку можно отправлять."""
    issues = []
    if product is None:
        issues.append(Issue("product_required", "product_slug", "Выберите кредитный продукт"))
    if draft.amount is None:
        issues.append(Issue("amount_required", "amount", "Укажите сумму кредита"))
    if draft.term_months is None:
        issues.append(Issue("term_required", "term_months", "Укажите срок кредита в месяцах"))
    if draft.purpose is None:
        issues.append(Issue("purpose_required", "purpose", "Укажите, на что нужен кредит"))
    elif draft.purpose == CreditPurpose.OTHER and not (draft.purpose_details or "").strip():
        issues.append(Issue("purpose_details_required", "purpose_details", "Опишите, на что пойдут деньги"))
    if not company.inn:
        issues.append(
            Issue(
                "company_inn_required",
                "company.inn",
                "Укажите ИНН компании в профиле — без него банк не сможет проверить компанию",
            )
        )
    if product is None:
        return issues

    name = f"«{product.name}»"
    if draft.amount is not None and not product.min_amount <= draft.amount <= product.max_amount:
        issues.append(
            Issue(
                "amount_out_of_range",
                "amount",
                f"Для {name} сумма — от {rub(product.min_amount)} до {rub(product.max_amount)}",
            )
        )
    if (
        draft.term_months is not None
        and not product.min_term_months <= draft.term_months <= product.max_term_months
    ):
        issues.append(
            Issue(
                "term_out_of_range",
                "term_months",
                f"Для {name} срок — от {product.min_term_months} до {product.max_term_months} мес.",
            )
        )
    if draft.purpose is not None and draft.purpose not in product.purposes:
        suitable = ", ".join(f"«{PURPOSE_TITLES[purpose]}»" for purpose in product.purposes)
        issues.append(
            Issue(
                "purpose_not_supported",
                "purpose",
                f"{name} не выдаётся на цель «{PURPOSE_TITLES[draft.purpose]}». Подходят: {suitable}",
            )
        )
    if company.legal_form not in product.legal_forms:
        issues.append(
            Issue(
                "legal_form_not_supported",
                "product_slug",
                f"{name} недоступен для {LEGAL_FORM_LABELS[company.legal_form]} — выберите другой продукт",
            )
        )
    if product.requires_collateral and not draft.has_collateral:
        issues.append(
            Issue("collateral_required", "has_collateral", f"Для {name} нужен залог: недвижимость, техника")
        )
    if company.annual_revenue < product.min_annual_revenue:
        issues.append(
            Issue(
                "revenue_below_minimum",
                "product_slug",
                f"Для {name} нужна выручка от {rub(product.min_annual_revenue)} в год — у компании "
                f"{rub(company.annual_revenue)}. Подберите другой продукт",
            )
        )
    age = company.business_age_months
    if age is not None and age < product.min_business_age_months:
        issues.append(
            Issue(
                "business_too_young",
                "product_slug",
                f"Для {name} нужен стаж бизнеса от {product.min_business_age_months} мес. — у компании {age}",
            )
        )
    return issues


def bank_issues(
    draft: Draft, product: CreditProductData, company: CompanyProfile, documents: set[DocumentKind]
) -> list[Issue]:
    """Проверка полноты банком: чего не хватает для решения по этому продукту и сумме."""
    issues = []
    collateral = draft.details.get("collateral") or {}
    if (draft.has_collateral or product.requires_collateral) and not (
        (collateral.get("description") or "").strip() and collateral.get("value")
    ):
        issues.append(
            Issue(
                "collateral_details",
                "details.collateral",
                "Опишите залог: что это за имущество и его примерную стоимость",
            )
        )
    needs_statements = (
        draft.amount or 0
    ) >= STATEMENTS_FROM_AMOUNT or product.product_type in STATEMENTS_PRODUCT_TYPES
    if needs_statements and DocumentKind.FINANCIAL_STATEMENT not in documents:
        issues.append(
            Issue(
                "financial_statement",
                "documents.financial_statement",
                "Загрузите бухгалтерскую отчётность за последний год",
            )
        )
    if company.revenue_source == "none":
        issues.append(
            Issue(
                "annual_revenue",
                "company.declared_annual_revenue",
                "Укажите в профиле компании выручку за последний год",
            )
        )
    return issues
