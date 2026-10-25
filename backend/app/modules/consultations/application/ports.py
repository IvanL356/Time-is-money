"""Порт консультаций: ИИ-ассистент. Реализации — StubAgent (domain) и ModelAgent (infrastructure)."""

from typing import Protocol

from app.modules.consultations.domain.values import AgentReply, AgentRequest


class AssistantAgent(Protocol):
    name: str

    async def reply(self, request: AgentRequest) -> AgentReply: ...
