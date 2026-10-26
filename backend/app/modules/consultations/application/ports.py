"""Порт консультаций: ИИ-ассистент. Реализации — StubAgent (domain) и ModelAgent (infrastructure).

data — откуда ассистент может попросить дополнительные сведения (протокол need_data): модель
в БД не ходит, бэкенд читает разрешённые поля сам."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from app.modules.consultations.domain.values import AgentReply, AgentRequest

DataProvider = Callable[[list[str]], Awaitable[dict[str, Any]]]


class AssistantAgent(Protocol):
    name: str

    async def reply(self, request: AgentRequest, data: DataProvider | None = None) -> AgentReply: ...
