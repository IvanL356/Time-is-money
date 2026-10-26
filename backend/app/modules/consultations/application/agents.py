import logging

from app.integrations.ml.errors import MLBadResponse, MLUnavailable
from app.integrations.ml.transports import get_transport
from app.modules.consultations.application.ports import AssistantAgent, DataProvider
from app.modules.consultations.domain.stub_agent import StubAgent
from app.modules.consultations.domain.values import AgentReply, AgentRequest
from app.modules.consultations.infrastructure.config import AssistantBackend, assistant_settings
from app.modules.consultations.infrastructure.model_agent import ModelAgent
from app.modules.consultations.infrastructure.openai_agent import OpenAICompatibleAgent

logger = logging.getLogger(__name__)

FALLBACK_NOTE = "ИИ-ассистент сейчас недоступен — отвечаю по встроенным правилам."


class FallbackAgent:
    """Модель не ответила — отвечает встроенный ассистент, а не ошибка 502: основной сценарий
    от ИИ не зависит. name — кто ответил на этот раз (для журнала)."""

    def __init__(self, primary: AssistantAgent, fallback: AssistantAgent) -> None:
        self.primary, self.fallback = primary, fallback
        self.name, self.used_fallback = primary.name, False

    async def reply(self, request: AgentRequest, data: DataProvider | None = None) -> AgentReply:
        try:
            return await self.primary.reply(request, data)
        except (MLUnavailable, MLBadResponse):
            logger.warning("Ассистент: модель не ответила — отвечает встроенный ассистент")
            self.name, self.used_fallback = f"{self.fallback.name}_fallback", True
            reply = await self.fallback.reply(request, data)
            return reply.model_copy(update={"content": f"{FALLBACK_NOTE}\n\n{reply.content}"})


def get_agent() -> AssistantAgent:
    """Кто отвечает в консультации: ASSISTANT_BACKEND=ml — модель ML-команды, openai — сторонний
    LLM с OpenAI-совместимым API (не ответили — встроенный ассистент), иначе сразу встроенный."""
    if assistant_settings.ASSISTANT_BACKEND == AssistantBackend.ML:
        return FallbackAgent(ModelAgent(get_transport()), StubAgent())
    if assistant_settings.ASSISTANT_BACKEND == AssistantBackend.OPENAI:
        return FallbackAgent(OpenAICompatibleAgent(), StubAgent())
    return StubAgent()
