import tempfile
from enum import StrEnum
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApplicationsConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Сроки, после которых заявка закрывается (docs/assumptions.md, A11)
    DRAFT_TTL_DAYS: int = Field(default=30, ge=1, description="Черновик без изменений")
    NEEDS_INFO_TTL_DAYS: int = Field(default=14, ge=1, description="Ответ на уточнения банка")
    SIGN_TTL_DAYS: int = Field(default=10, ge=1, description="Подписание документов")
    # Срок предложения банка — в кредитной политике (offer_valid_days)
    EXPIRE_EVERY_SECONDS: float = Field(
        default=60, gt=0, description="Как часто воркер закрывает просроченные"
    )
    # True — шаги конвейера выполняются сразу после действия клиента, в том же процессе: клиент
    # видит результат проверки в ответе. Отложенное (повторы при недоступном источнике, сбои)
    # выполняет воркер (python -m app.cli.worker). False — всё выполняет воркер
    PIPELINE_INLINE: bool = True
    # Источник не ответил — пауза перед новой попыткой, с; после последней — заявку решает менеджер
    ENRICHMENT_RETRY_DELAYS_SECONDS: list[int] = [10, 30, 60]
    JOB_MAX_ATTEMPTS: int = Field(default=20, ge=1, description="После стольких сбоев задача — failed")
    WORKER_POLL_SECONDS: float = Field(default=2.0, gt=0, description="Как часто воркер смотрит очередь")
    # Пульс воркера: файл обновляется на каждом проходе очереди и между задачами. Старше
    # WORKER_HEARTBEAT_MAX_AGE_SECONDS — воркер завис (python -m app.cli.worker --check, healthcheck)
    WORKER_HEARTBEAT_FILE: Path = Path(tempfile.gettempdir()) / "alfa-worker.alive"
    WORKER_HEARTBEAT_MAX_AGE_SECONDS: float = Field(default=120, gt=0)


applications_settings = ApplicationsConfig()


class ExplainerBackend(StrEnum):
    TEMPLATE = "template"  # шаблонный пересказ — по умолчанию, без ИИ
    ML = "ml"  # ИИ-модель ML-команды; не ответила — шаблон


class ExplainerConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    EXPLAINER_BACKEND: ExplainerBackend = ExplainerBackend.TEMPLATE
    EXPLAIN_TIMEOUT_SECONDS: float = Field(
        default=20, gt=0, description="Сколько ждать модель, потом — шаблон"
    )


explainer_settings = ExplainerConfig()
