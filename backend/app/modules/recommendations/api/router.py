import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.database import CatalogDb, CoreDb
from app.modules.identity.api.dependencies import CurrentUser
from app.modules.recommendations.application import services
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.application.scorers import get_scorer
from app.modules.recommendations.domain.calculator import CalculatorRequest, CalculatorResult
from app.modules.recommendations.domain.values import LoanRequest, RecommendationResult

router = APIRouter(prefix="/companies/{company_id}/recommendations", tags=["Подбор кредита"])


@router.post("", response_model=RecommendationResult)
async def recommend(
    company_id: uuid.UUID,
    loan: LoanRequest,
    user: CurrentUser,
    core_db: CoreDb,
    catalog_db: CatalogDb,
    scorer: Annotated[CreditScorer, Depends(get_scorer)],
):
    """Подбор кредита для своей компании: продукты с оценкой одобрения, ставкой и платежом,
    плюс неподходящие продукты с причинами. Расчёт без сохранения — история есть у консультаций."""
    return await services.recommend_for_company(core_db, catalog_db, company_id, user.id, loan, scorer)


calculator_router = APIRouter(prefix="/calculator", tags=["Калькулятор"])


@calculator_router.post("", response_model=CalculatorResult)
async def calculate(data: CalculatorRequest, catalog_db: CatalogDb):
    """Платёж, переплата и график — без входа, ещё до выбора компании. С продуктом — для нижней
    и верхней границы его ставки (точную ставку назначит кредитное решение)."""
    return await services.calculate(catalog_db, data)
