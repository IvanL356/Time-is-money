from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseSettings):
    """Сторонний ИИ-провайдер с OpenAI-совместимым API (OpenRouter, vLLM, Ollama, LM Studio…).
    Включается ASSISTANT_BACKEND=openai; по умолчанию не настроен. Ключ — только в .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    LLM_BASE_URL: str = ""  # адрес до /chat/completions, например https://openrouter.ai/api/v1
    LLM_API_KEY: str = ""  # уходит в Authorization: Bearer; пусто — без заголовка (локальный сервер)
    LLM_MODEL: str = ""  # имя модели у провайдера, например qwen/qwen-2.5-7b-instruct
    LLM_TIMEOUT_SECONDS: float = 60.0
    LLM_TEMPERATURE: float = 0.2

    @property
    def is_configured(self) -> bool:
        return bool(self.LLM_BASE_URL and self.LLM_MODEL)


llm_settings = LLMConfig()
