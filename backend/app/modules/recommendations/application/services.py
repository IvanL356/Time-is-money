"""Подбор кредита — публичный фасад модуля (его вызывает и консультация)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.application import services as catalog
from app.modules.catalog.domain.values import CreditProductData
from app.modules.companies.application import services as companies
from app.modules.companies.domain.values import CompanyProfile
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.domain import calculator
from app.modules.recommendations.domain.calculator import CalculatorRequest, CalculatorResult
from app.modules.recommendations.domain.eligibility import check_eligibility, explain_fit
from app.modules.recommendations.domain.finance import annuity_payment, estimated_rate, final_score
from app.modules.recommendations.domain.rule_based_scorer import profile_facts
from app.modules.recommendations.domain.strategy_limits import GradeSource, StrategyLimits
from app.modules.recommendations.domain.strategy_limits import calculate as calculate_strategy_limits
from app.modules.recommendations.domain.values import (
    CompanyFeatures,
    LoanRequest,
    ProductFeatures,
    RecommendationItem,
    RecommendationResult,
    RejectedProduct,
    ScoringRequest,
)
from app.modules.scoring.application import services as scoring
from app.modules.scoring.domain.constants import RiskGrade


async def recommend_for_company(
    core_session: AsyncSession,
    catalog_session: AsyncSession,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    loan: LoanRequest,
    scorer: CreditScorer,
) -> RecommendationResult:
    """Подбор для компании, где пользователь — участник. Чужая компания — CompanyNotFound."""
    profile = await companies.get_profile(core_session, company_id, user_id)
    return await recommend(catalog_session, profile, loan, scorer)


def strategy_limits(company: CompanyProfile, grade: RiskGrade | None = None) -> StrategyLimits:
    """Лимиты по стратегиям по последним 6 месяцам профиля. grade — класс риска из оценки заявки;
    его нет (заявок ещё не было) — предварительный класс по профилю, как в подборе кредита.

    Клиенту профиль — текущий (класс берёт модуль заявок), менеджеру — снимок на момент отправки."""
    source = GradeSource.APPLICATION
    if grade is None:
        facts = profile_facts(CompanyFeatures.model_validate(company.model_dump()))
        grade, source = scoring.assess(facts, is_partial=True).grade, GradeSource.PROFILE
    return calculate_strategy_limits(
        [month.revenue for month in company.finances],
        [month.profit for month in company.finances],
        company.recommended_strategy,
        grade,
        source,
    )


async def recommend(
    catalog_session: AsyncSession, company: CompanyProfile, loan: LoanRequest, scorer: CreditScorer
) -> RecommendationResult:
    products = await catalog.list_products(catalog_session)
    # Каталог прочитан — закрываем транзакцию до скоринга: модель может отвечать долго
    await catalog_session.commit()

    eligible: list[CreditProductData] = []
    rejected: list[RejectedProduct] = []
    for product in products:
        if problems := check_eligibility(product, company, loan):
            rejected.append(RejectedProduct(product_id=product.id, name=product.name, reasons=problems))
        else:
            eligible.append(product)

    items: list[RecommendationItem] = []
    if eligible:
        request = ScoringRequest(
            company=CompanyFeatures.model_validate(company.model_dump()),
            loan=loan,
            products=[
                ProductFeatures(product_id=p.id, **p.model_dump(include=_PRODUCT_FEATURES)) for p in eligible
            ],
        )
        scores = {score.product_id: score for score in await scorer.score(request)}
        for product in eligible:
            if not (product_score := scores.get(product.id)):
                continue
            probability = product_score.approval_probability
            rate = estimated_rate(product, probability)
            payment = annuity_payment(loan.amount, rate, loan.term_months)
            fit_reasons, fit_warnings = explain_fit(product, company, loan)
            items.append(
                RecommendationItem(
                    product=product,
                    score=final_score(product, probability, rate, loan.purpose),
                    approval_probability=probability,
                    estimated_rate=rate,
                    monthly_payment=payment,
                    total_overpayment=payment * loan.term_months - loan.amount,
                    reasons=[*fit_reasons, *product_score.reasons],
                    warnings=[*product_score.warnings, *fit_warnings],
                )
            )
        items.sort(key=lambda item: item.score, reverse=True)

    return RecommendationResult(request=loan, scorer=scorer.name, items=items, rejected=rejected)


_PRODUCT_FEATURES = {"product_type", "rate_from", "rate_to", "requires_collateral"}


async def calculate(catalog_session: AsyncSession, request: CalculatorRequest) -> CalculatorResult:
    """Калькулятор: ставка — из продукта (диапазон) или указанная клиентом."""
    product = None
    if request.product_slug:
        product = await catalog.get_product_by_slug(catalog_session, request.product_slug)
    return calculator.calculate(request, product)
