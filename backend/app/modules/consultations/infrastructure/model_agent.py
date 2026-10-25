"""Ответы ИИ-модели ML-команды: задача chat по контракту docs/ML_INTEGRATION.md."""

from pydantic import ValidationError

from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse
from app.integrations.ml.transports import MLTransport
from app.modules.consultations.domain.values import AgentReply, AgentRequest


class ModelAgent:
    name = "ml_model"

    def __init__(self, transport: MLTransport) -> None:
        self.transport = transport

    async def reply(self, request: AgentRequest) -> AgentReply:
        payload = await self.transport.exchange(MLTask.CHAT, request.model_dump(mode="json"))
        try:
            return AgentReply.model_validate(payload)
        except ValidationError as exc:
            raise MLBadResponse() from exc
