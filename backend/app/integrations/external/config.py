from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ExternalSourcesConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # В docker compose — http://mocks:8090; локально — мок-сервис, запущенный рядом
    EXTERNAL_SOURCES_URL: str = "http://127.0.0.1:8090"
    EXTERNAL_TIMEOUT_SECONDS: float = Field(default=3.0, gt=0, description="Таймаут одной попытки")
    EXTERNAL_RETRIES: int = Field(default=2, ge=0, description="Повторов после первой попытки")
    EXTERNAL_RETRY_BACKOFF_SECONDS: float = Field(default=0.3, ge=0, description="Пауза перед 1-м повтором")
    EXTERNAL_RETRY_MAX_WAIT_SECONDS: float = Field(
        default=2.0, ge=0, description="Предел паузы и Retry-After"
    )


external_settings = ExternalSourcesConfig()
