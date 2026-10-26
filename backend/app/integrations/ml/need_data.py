"""Протокол need_data: модель просит у бэкенда данные, а не ходит в БД сама.

Вместо ответа модель может вернуть ``{"need_data": ["company.finances", ...]}``. Бэкенд выдаёт
только поля из разрешённого для задачи перечня — читает их сам и повторяет запрос с тем же
payload плюс ``provided`` (что выдано) и ``denied`` (что запрашивать нельзя). Раундов не больше
ML_MAX_DATA_ROUNDS: модель, которая всё ещё просит данные, считается не ответившей — дальше
сработает запасной ответ. Работает поверх любого транспорта (файлы или HTTP).
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from app.integrations.ml.config import ml_settings
from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse
from app.integrations.ml.transports import MLTransport

logger = logging.getLogger(__name__)

# Выдать запрошенные поля: {"company.finances": [...], ...}
DataProvider = Callable[[list[str]], Awaitable[dict[str, Any]]]


async def exchange_with_data(
    transport: MLTransport,
    task: MLTask,
    payload: dict[str, Any],
    *,
    allowed: frozenset[str],
    provide: DataProvider,
    max_rounds: int | None = None,
) -> dict[str, Any]:
    rounds = ml_settings.ML_MAX_DATA_ROUNDS if max_rounds is None else max_rounds
    provided: dict[str, Any] = {}
    denied: list[str] = []
    request = dict(payload)
    for _ in range(rounds + 1):
        answer = await transport.exchange(task, request)
        wanted = answer.get("need_data")
        if not wanted:
            return answer
        if not isinstance(wanted, list) or not all(isinstance(field, str) for field in wanted):
            raise MLBadResponse()
        fresh = [field for field in wanted if field in allowed and field not in provided]
        denied = sorted(set(denied) | {field for field in wanted if field not in allowed})
        logger.info("ML %s: модель просит %s, выдаём %s, нельзя %s", task, wanted, fresh, denied)
        if fresh:
            provided |= await provide(fresh)
        request = {**payload, "provided": provided, "denied": denied}
    logger.warning("ML %s: модель просит данные дольше %s раундов — ответ не получен", task, rounds)
    raise MLBadResponse()
