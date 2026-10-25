"""Подбор кредита — публичный фасад модуля (его вызывает и консультация)."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.application import services as catalog
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.application import services as companies
from app.modules.companies.domain.values import CompanyProfile
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.domain.eligibility import check_eligibility
from app.modules.recommendations.domain.finance import annuity_payment, estimated_rate, final_score
from app.modules.recommendations.domain.values import (
    Borrower,
    CompanyFeatures,
    LoanRequest,
    ProductFeatures,
    RecommendationItem,
    RecommendationResult,
    RejectedProduct,
    ScoringRequest,
)


def borrower_from_profile(profile: CompanyProfile) -> Borrower:
    return Borrower.model_validate(profile.model_dump())


async def recommend_for_company(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    company_ref: str,
    loan: LoanRequest,
    scorer: CreditScorer,
) -> RecommendationResult:
    """Подбор для компании кабинета (по id или коду). Нет такой — CompanyNotFound."""
    profile = await companies.get_profile(core_session, company_ref)
    return await recommend(catalog_session, borrower_from_profile(profile), loan, scorer)


async def recommend(
    catalog_session: AsyncSession, borrower: Borrower, loan: LoanRequest, scorer: CreditScorer
) -> RecommendationResult:
    products = await catalog.list_products(catalog_session)
    # Каталог прочитан — закрываем транзакцию до скоринга: модель может отвечать долго
    await catalog_session.commit()

    eligible: list[tuple[CreditProductData, list[str]]] = []
    rejected: list[RejectedProduct] = []
    for product in products:
        problems, unchecked = check_eligibility(product, borrower, loan)
        if problems:
            rejected.append(RejectedProduct(product_id=product.id, name=product.name, reasons=problems))
        else:
            eligible.append((product, unchecked))

    items: list[RecommendationItem] = []
    if eligible:
        request = ScoringRequest(
            company=CompanyFeatures.model_validate(borrower.model_dump()),
            loan=loan,
            products=[
                ProductFeatures(product_id=p.id, **p.model_dump(include=_PRODUCT_FEATURES))
                for p, _ in eligible
            ],
        )
        scores = {score.product_id: score for score in await scorer.score(request)}
        for product, unchecked in eligible:
            if not (product_score := scores.get(product.id)):
                continue
            probability = product_score.approval_probability
            rate = estimated_rate(product, probability)
            payment = annuity_payment(loan.amount, rate, loan.term_months)
            items.append(
                RecommendationItem(
                    product=product,
                    score=final_score(product, probability, rate, loan.purpose),
                    approval_probability=probability,
                    estimated_rate=rate,
                    monthly_payment=payment,
                    total_overpayment=payment * loan.term_months - loan.amount,
                    reasons=product_score.reasons,
                    warnings=[*product_score.warnings, *unchecked],
                )
            )
        items.sort(key=lambda item: item.score, reverse=True)

    return RecommendationResult(request=loan, scorer=scorer.name, items=items, rejected=rejected)


_PRODUCT_FEATURES = {"product_type", "rate_from", "rate_to", "requires_collateral"}
