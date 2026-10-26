"""Пересказ решения ИИ-моделью ML-команды: задача explain по контракту docs/ML_INTEGRATION.md.

Модель только пересказывает готовое решение — исход, условия и причины ей приходят уже
решёнными. Нужно больше сведений — просит их через need_data из разрешённого перечня.
"""

from typing import Any

from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse
from app.integrations.ml.need_data import DataProvider, exchange_with_data
from app.integrations.ml.transports import MLTransport

MAX_TEXT = 4000  # длиннее — модель, видимо, ушла не туда


class ModelExplainer:
    def __init__(self, transport: MLTransport) -> None:
        self.transport = transport

    async def explain(
        self, payload: dict[str, Any], *, allowed: frozenset[str], provide: DataProvider
    ) -> str:
        answer = await exchange_with_data(
            self.transport, MLTask.EXPLAIN, payload, allowed=allowed, provide=provide
        )
        text = answer.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise MLBadResponse()
        return text.strip()
