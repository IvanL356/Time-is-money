"""Конверт обмена с моделью. Содержимое payload задают модули (scoring, chat)."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from app.core.schemas import CustomModel


class MLTask(StrEnum):
    CHAT = "chat"  # ответ ассистента в диалоге
    SCORE = "score"  # оценка вероятности одобрения по продуктам
    EXPLAIN = "explain"  # пересказ решения банка простым языком


class MLRequest(CustomModel):
    request_id: str
    task: MLTask
    created_at: datetime
    payload: dict[str, Any]


class MLResponseStatus(StrEnum):
    OK = "ok"
    ERROR = "error"


class MLResponse(CustomModel):
    request_id: str
    status: MLResponseStatus = MLResponseStatus.OK
    payload: dict[str, Any] | None = None
    error: str | None = None
