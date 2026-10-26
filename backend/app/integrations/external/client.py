"""HTTP-клиент внешних источников с таймаутами и повторами.

Политика отказоустойчивости:
* у каждой попытки свой таймаут (EXTERNAL_TIMEOUT_SECONDS) — и httpx, и общий на весь обмен;
* на таймаут, обрыв соединения, 5xx и 429 — повтор с растущей паузой (0,3 → 0,6 с …),
  Retry-After источника учитывается, но не больше EXTERNAL_RETRY_MAX_WAIT_SECONDS;
* 404 — «сведений нет», это ответ, а не сбой: не повторяем;
* ответ не по контракту — SourceInvalidResponse, тоже без повтора (повтор не поможет).
"""

import logging
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

import anyio
import httpx
from pydantic import BaseModel, ValidationError

from app.core.context import current_request_id
from app.integrations.external.config import external_settings
from app.integrations.external.contracts import CreditReport, RegistryRecord, Source, TaxProfile
from app.integrations.external.errors import (
    CallMeta,
    SourceInvalidResponse,
    SourceNotFound,
    SourceUnavailable,
)

logger = logging.getLogger(__name__)

Model = TypeVar("Model", bound=BaseModel)
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


def _trace() -> dict[str, str]:
    """Номер запроса пользователя — и в мок: по нему связываются логи бэкенда и источника."""
    request_id = current_request_id()
    return {"X-Request-Id": request_id} if request_id else {}


class ExternalSources:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float,
        retries: int,
        backoff: float,
        max_wait: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.max_wait = max_wait
        self.transport = transport  # в тестах — ASGITransport к мок-сервису в том же процессе

    async def registry(self, inn: str) -> tuple[RegistryRecord, CallMeta]:
        return await self._call(Source.REGISTRY, "GET", f"/registry/v1/companies/{inn}", RegistryRecord)

    async def tax_profile(self, inn: str) -> tuple[TaxProfile, CallMeta]:
        return await self._call(
            Source.TRANSPARENT_BUSINESS, "GET", f"/transparent-business/v1/companies/{inn}", TaxProfile
        )

    async def credit_report(self, inn: str, consent_given_at: datetime) -> tuple[CreditReport, CallMeta]:
        body = {
            "inn": inn,
            "consent": {
                "given": True,
                "given_at": consent_given_at.isoformat(),
                "purpose": "credit_application",
            },
        }
        return await self._call(Source.CREDIT_BUREAU, "POST", "/credit-bureau/v1/reports", CreditReport, body)

    async def _call(
        self, source: Source, method: str, path: str, model: type[Model], body: dict[str, Any] | None = None
    ) -> tuple[Model, CallMeta]:
        started = time.monotonic()

        def meta(attempts: int) -> CallMeta:
            return CallMeta(attempts=attempts, latency_ms=round((time.monotonic() - started) * 1000))

        async with httpx.AsyncClient(
            base_url=self.base_url, timeout=self.timeout, transport=self.transport
        ) as client:
            for attempt in range(1, self.retries + 2):
                wait = min(self.backoff * 2 ** (attempt - 1), self.max_wait)
                try:
                    with anyio.fail_after(self.timeout):
                        response = await client.request(method, path, json=body, headers=_trace())
                except (httpx.TimeoutException, httpx.TransportError, TimeoutError) as exc:
                    reason = type(exc).__name__
                else:
                    if response.status_code == 404:
                        raise SourceNotFound(source, meta(attempt))
                    if response.status_code not in RETRYABLE_STATUSES:
                        return self._parse(source, response, model, meta(attempt))
                    reason = f"HTTP {response.status_code}"
                    if retry_after := response.headers.get("Retry-After", "").strip():
                        wait = min(float(retry_after) if retry_after.isdigit() else wait, self.max_wait)
                if attempt <= self.retries:
                    logger.info("Источник %s: %s, повтор %d через %.1f с", source, reason, attempt, wait)
                    await anyio.sleep(wait)
                    continue
                logger.warning("Источник %s недоступен после %d попыток: %s", source, attempt, reason)
                raise SourceUnavailable(source, meta(attempt))
        raise AssertionError("цикл повторов всегда завершается ответом или ошибкой")  # pragma: no cover

    @staticmethod
    def _parse(
        source: Source, response: httpx.Response, model: type[Model], meta: CallMeta
    ) -> tuple[Model, CallMeta]:
        if response.status_code >= 400:
            logger.warning("Источник %s ответил %d", source, response.status_code)
            raise SourceInvalidResponse(source, meta)
        try:
            return model.model_validate(response.json()), meta
        except (ValueError, ValidationError) as exc:
            logger.warning("Источник %s: ответ не по контракту (%s)", source, type(exc).__name__)
            raise SourceInvalidResponse(source, meta) from exc


# Фабрика клиента: тесты подставляют клиент к мок-сервису в том же процессе. Ей пользуются и
# ручки (Depends), и конвейер заявок, который работает вне HTTP-запроса
_factory: Callable[[], ExternalSources] | None = None


def set_external_sources_factory(factory: Callable[[], ExternalSources] | None) -> None:
    global _factory
    _factory = factory


def get_external_sources() -> ExternalSources:
    """Клиент по настройкам окружения (или из фабрики, заданной в тестах)."""
    if _factory is not None:
        return _factory()
    return ExternalSources(
        external_settings.EXTERNAL_SOURCES_URL,
        timeout=external_settings.EXTERNAL_TIMEOUT_SECONDS,
        retries=external_settings.EXTERNAL_RETRIES,
        backoff=external_settings.EXTERNAL_RETRY_BACKOFF_SECONDS,
        max_wait=external_settings.EXTERNAL_RETRY_MAX_WAIT_SECONDS,
    )
