import logging

from app.integrations.ml.errors import MLBadResponse, MLUnavailable
from app.integrations.ml.transports import get_transport
from app.modules.decisions.application import services as decisions
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.domain.rule_based_scorer import RuleBasedScorer
from app.modules.recommendations.domain.values import ProductScore, ScoringRequest
from app.modules.recommendations.infrastructure.config import ScorerBackend, recommendations_settings
from app.modules.recommendations.infrastructure.model_scorer import ModelScorer
from app.modules.scoring.application import services as scoring

logger = logging.getLogger(__name__)


class FallbackScorer:
    """Модель не ответила — шансы считают встроенные правила, а не ошибка 502: подбор от ИИ не
    зависит. name — кто посчитал на этот раз (он же попадает в ответ подбора и в журнал)."""

    def __init__(self, primary: CreditScorer, fallback: CreditScorer) -> None:
        self.primary, self.fallback = primary, fallback
        self.name = primary.name

    async def score(self, request: ScoringRequest) -> list[ProductScore]:
        try:
            return await self.primary.score(request)
        except (MLUnavailable, MLBadResponse):
            logger.warning("Подбор: модель не ответила — шансы по встроенным правилам")
            self.name = f"{self.fallback.name}_fallback"
            return await self.fallback.score(request)


def _rules() -> RuleBasedScorer:
    return RuleBasedScorer(scoring.active_ruleset(), decisions.active_policy())


def get_scorer() -> CreditScorer:
    """Кто оценивает шансы: SCORER_BACKEND=ml — модель (не ответила — правила), иначе правила
    скоринга и кредитной политики — те же, по которым банк решает по заявке."""
    if recommendations_settings.SCORER_BACKEND == ScorerBackend.ML:
        return FallbackScorer(ModelScorer(get_transport()), _rules())
    return _rules()
