from enum import StrEnum
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class MLTransportKind(StrEnum):
    FILE = "file"  # обмен JSON-файлами через папку
    HTTP = "http"  # POST JSON в HTTP-сервис модели


class MLConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ML_TRANSPORT: MLTransportKind = MLTransportKind.FILE
    ML_TIMEOUT_SECONDS: float = 120.0  # локальная LLM может отвечать долго

    # file: бэкенд пишет requests/<id>.json, модель отвечает responses/<id>.json
    ML_EXCHANGE_DIR: Path = Path("ml_exchange")
    ML_POLL_INTERVAL_SECONDS: float = 0.2
    ML_KEEP_EXCHANGE_FILES: bool = False  # оставлять файлы после обмена — удобно для отладки

    # http: POST {ML_HTTP_URL}/{task}
    ML_HTTP_URL: str | None = None


ml_settings = MLConfig()
