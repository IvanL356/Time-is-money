"""Логи: одна JSON-строка на событие (LOG_FORMAT=json, по умолчанию) или текст для разработки.

В каждой записи — request_id запроса или задачи воркера. Тела запросов, пароли и токены в логи
не пишутся; адреса запросов к внешним источникам (в них ИНН) — тоже: httpx пишет только
предупреждения, а клиент источников ИНН не логирует.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.context import current_request_id

_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class LoggingConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    LOG_FORMAT: Literal["json", "text"] = "json"
    LOG_LEVEL: str = "INFO"


logging_settings = LoggingConfig()


# Служебные поля чужих логгеров, которым не место в JSON: у uvicorn — сообщение с ANSI-цветами
_DROPPED = frozenset({"color_message"})


def _extra(record: logging.LogRecord) -> dict:
    """Поля, переданные через extra={...}: method, path, status, duration_ms…"""
    return {key: value for key, value in vars(record).items() if key not in _STANDARD and key not in _DROPPED}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := current_request_id():
            entry["request_id"] = request_id
        entry |= _extra(record)
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        request_id = current_request_id()
        return f"{text} [{request_id}]" if request_id else text


def configure_logging() -> None:
    """Корневой логгер — в stdout выбранным форматом; uvicorn пишет через него же. Журнал
    запросов ведёт middleware (логгер app.request), поэтому access-лог uvicorn выключен."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if logging_settings.LOG_FORMAT == "json" else TextFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging_settings.LOG_LEVEL.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)  # в адресах запросов к источникам — ИНН
    logging.getLogger("alembic").setLevel(logging.WARNING)  # проверка схемы при старте — без подробностей
