"""Ошибки приложения. Без зависимостей от веб-фреймворка: их поднимают слои domain и application,
а в HTTP-ответ {"code", "detail"} их превращает app/core/error_handlers.py."""

from http import HTTPStatus


class AppError(Exception):
    """Базовая ошибка. Фронт получает {"code": ..., "detail": ...} со статусом status_code."""

    status_code: int = HTTPStatus.BAD_REQUEST
    code = "bad_request"
    detail = "Некорректный запрос"

    def __init__(self, detail: str | None = None, **extra) -> None:
        if detail:
            self.detail = detail
        # Дополнительные поля ответа — например, список того, что нужно исправить в заявке
        self.extra = extra
        super().__init__(self.detail)


class NotFound(AppError):
    status_code = HTTPStatus.NOT_FOUND
    code = "not_found"
    detail = "Объект не найден"


class PermissionDenied(AppError):
    status_code = HTTPStatus.FORBIDDEN
    code = "permission_denied"
    detail = "Недостаточно прав"


class NotAuthenticated(AppError):
    status_code = HTTPStatus.UNAUTHORIZED
    code = "not_authenticated"
    detail = "Требуется авторизация"


class Conflict(AppError):
    status_code = HTTPStatus.CONFLICT
    code = "conflict"
    detail = "Конфликт данных"


class ExternalServiceError(AppError):
    status_code = HTTPStatus.BAD_GATEWAY
    code = "external_service_error"
    detail = "Внешний сервис недоступен"
