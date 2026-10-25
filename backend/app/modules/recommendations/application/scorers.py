from app.integrations.ml.transports import get_transport
from app.modules.recommendations.application.ports import CreditScorer
from app.modules.recommendations.domain.rule_based_scorer import RuleBasedScorer
from app.modules.recommendations.infrastructure.config import ScorerBackend, recommendations_settings
from app.modules.recommendations.infrastructure.model_scorer import ModelScorer


def get_scorer() -> CreditScorer:
    """Кто оценивает шансы: SCORER_BACKEND=ml — модель, иначе встроенные правила."""
    if recommendations_settings.SCORER_BACKEND == ScorerBackend.ML:
        return ModelScorer(get_transport())
    return RuleBasedScorer()
