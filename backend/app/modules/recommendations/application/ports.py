"""Порты подбора: что сервису нужно от внешнего мира. Реализации — RuleBasedScorer (domain)
и ModelScorer (infrastructure, ИИ-модель ML-команды)."""

from typing import Protocol

from app.modules.recommendations.domain.values import ProductScore, ScoringRequest


class CreditScorer(Protocol):
    name: str

    async def score(self, request: ScoringRequest) -> list[ProductScore]: ...
