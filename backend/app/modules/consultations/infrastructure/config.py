from enum import StrEnum

from pydantic_settings import BaseSettings, SettingsConfigDict


class AssistantBackend(StrEnum):
    STUB = "stub"  # встроенный ассистент без LLM
    ML = "ml"  # локальная модель ML-команды (транспорт — app/integrations/ml)
    OPENAI = "openai"  # сторонний LLM с OpenAI-совместимым API (app/integrations/llm)


class AssistantConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ASSISTANT_BACKEND: AssistantBackend = AssistantBackend.STUB
    ASSISTANT_HISTORY_LIMIT: int = 30


assistant_settings = AssistantConfig()
