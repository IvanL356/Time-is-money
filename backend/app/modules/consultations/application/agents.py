from app.integrations.ml.transports import get_transport
from app.modules.consultations.application.ports import AssistantAgent
from app.modules.consultations.domain.stub_agent import StubAgent
from app.modules.consultations.infrastructure.config import AssistantBackend, assistant_settings
from app.modules.consultations.infrastructure.model_agent import ModelAgent


def get_agent() -> AssistantAgent:
    """Кто отвечает в консультации: ASSISTANT_BACKEND=ml — модель, иначе встроенный ассистент."""
    if assistant_settings.ASSISTANT_BACKEND == AssistantBackend.ML:
        return ModelAgent(get_transport())
    return StubAgent()
