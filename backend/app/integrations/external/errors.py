from dataclasses import dataclass
from http import HTTPStatus

from app.core.errors import ExternalServiceError
from app.integrations.external.contracts import SOURCE_TITLES, Source


@dataclass(frozen=True)
class CallMeta:
    """Как прошёл вызов источника: для журнала обогащения и логов."""

    attempts: int
    latency_ms: int


class SourceError(ExternalServiceError):
    def __init__(self, source: Source, meta: CallMeta, detail: str | None = None) -> None:
        self.source = source
        self.meta = meta
        super().__init__(detail or self.detail.format(source=SOURCE_TITLES[source]))


class SourceUnavailable(SourceError):
    """Не ответил за таймаут или вернул ошибку — и так после всех повторов."""

    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "source_unavailable"
    detail = "Источник «{source}» временно недоступен, попробуйте позже"


class SourceNotFound(SourceError):
    """Источник ответил: сведений по этому ИНН нет. Это результат проверки, а не сбой."""

    status_code = HTTPStatus.NOT_FOUND
    code = "source_not_found"
    detail = "В источнике «{source}» нет сведений по этому ИНН"


class SourceInvalidResponse(SourceError):
    status_code = HTTPStatus.BAD_GATEWAY
    code = "source_invalid_response"
    detail = "Источник «{source}» ответил в неожиданном формате"
