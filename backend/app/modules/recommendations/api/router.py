from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.database import CatalogDb, CoreDb
from app.modules.recommendations.application import services
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.application.scorers import get_scorer
from app.modules.recommendations.domain.values import LoanRequest, RecommendationResult

router = APIRouter(prefix="/companies/{company_ref}/recommendations", tags=["Подбор кредита"])


@router.post("", response_model=RecommendationResult)
async def recommend(
    company_ref: Annotated[str, Path(min_length=1, max_length=64, description="id компании или её код")],
    loan: LoanRequest,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    scorer: Annotated[CreditScorer, Depends(get_scorer)],
):
    """Подбор кредита для компании: продукты с оценкой одобрения, ставкой и платежом, плюс
    неподходящие продукты с причинами. Расчёт без сохранения — история есть у консультаций."""
    return await services.recommend_for_company(core_db, catalog_db, company_ref, loan, scorer)
