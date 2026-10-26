from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MockConfig(BaseSettings):
    """Поведение мок-сервисов по умолчанию. Переменные — с префиксом MOCK_: MOCK_ERROR_RATE=0.2."""

    model_config = SettingsConfigDict(env_prefix="MOCK_", env_file=".env", extra="ignore")

    LATENCY_MS: int = Field(default=150, ge=0, description="Базовая задержка ответа")
    JITTER_MS: int = Field(default=100, ge=0, description="Случайная добавка к задержке: 0…JITTER_MS")
    ERROR_RATE: float = Field(default=0.0, ge=0, le=1, description="Доля ответов 503")
    TIMEOUT_RATE: float = Field(default=0.0, ge=0, le=1, description="Доля ответов дольше таймаута клиента")
    TIMEOUT_DELAY_MS: int = Field(default=10_000, ge=0, description="Сколько «висит» ответ-таймаут")
    # Пусто — управление сбоями без токена (локальный стенд). Задан — нужен заголовок X-Control-Token
    CONTROL_TOKEN: str = ""
    FAULT_SEED: int | None = None  # зерно случайных сбоев: для воспроизводимых прогонов
