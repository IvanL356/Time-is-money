"""Ответы ИИ-модели ML-команды: задача chat по контракту docs/ML_INTEGRATION.md."""

from pydantic import ValidationError

from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse
from app.integrations.ml.need_data import DataProvider, exchange_with_data
from app.integrations.ml.transports import MLTransport
from app.modules.consultations.domain.values import AgentReply, AgentRequest

# Что ассистент может попросить через need_data: заявки компании — статус и что дальше; лимиты
# по стратегиям — их сравнивает «Виктор» (ai/INTEGRATION.md)
CHAT_DATA = frozenset({"company.applications", "company.strategy_limits"})
REPLY_FIELDS = frozenset(AgentReply.model_fields) - {"extras"}
# Пределы запроса «Виктора» (ai/src/credit_intent/schemas.py): длиннее — 422 invalid_chat_payload
MAX_MESSAGES = 30
MAX_MESSAGE_CHARS = 4000


class ModelAgent:
    name = "ml_model"

    def __init__(self, transport: MLTransport) -> None:
        self.transport = transport

    async def reply(self, request: AgentRequest, data: DataProvider | None = None) -> AgentReply:
        body = request.model_dump(mode="json")
        body["messages"] = [
            message | {"content": message["content"][:MAX_MESSAGE_CHARS]}
            for message in body["messages"][-MAX_MESSAGES:]
            if message["content"].strip()
        ]
        if data is None:
            payload = await self.transport.exchange(MLTask.CHAT, body)
        else:
            body["available_data"] = sorted(CHAT_DATA)
            payload = await exchange_with_data(
                self.transport, MLTask.CHAT, body, allowed=CHAT_DATA, provide=data
            )
        try:
            reply = AgentReply.model_validate(payload)
        except ValidationError as exc:
            raise MLBadResponse() from exc
        extras = {key: value for key, value in payload.items() if key not in REPLY_FIELDS}
        return reply.model_copy(update={"extras": extras})
