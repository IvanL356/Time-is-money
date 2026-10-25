"""Оценка шансов ИИ-моделью ML-команды: задача score по контракту docs/ML_INTEGRATION.md."""

from pydantic import ValidationError

from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse
from app.integrations.ml.transports import MLTransport
from app.modules.recommendations.domain.values import ProductScore, ScoringRequest, ScoringResponse


class ModelScorer:
    name = "ml_model"

    def __init__(self, transport: MLTransport) -> None:
        self.transport = transport

    async def score(self, request: ScoringRequest) -> list[ProductScore]:
        payload = await self.transport.exchange(MLTask.SCORE, request.model_dump(mode="json"))
        try:
            return ScoringResponse.model_validate(payload).scores
        except ValidationError as exc:
            raise MLBadResponse() from exc
