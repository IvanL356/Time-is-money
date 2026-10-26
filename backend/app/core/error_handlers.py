"""Единый формат ошибок API: {"code", "detail"}; у 422 ещё список полей "errors"."""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError, NotAuthenticated


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if isinstance(exc, NotAuthenticated) else None
    return JSONResponse(
        status_code=int(exc.status_code),
        content={"code": exc.code, "detail": exc.detail, **getattr(exc, "extra", {})},
        headers=headers,
    )


# Тексты для частых ошибок Pydantic: стандартные сообщения FastAPI английские и технические
VALIDATION_MESSAGES = {
    "missing": "обязательное поле",
    "string_too_short": "слишком короткое значение (минимум {min_length})",
    "string_too_long": "слишком длинное значение (максимум {max_length})",
    "string_pattern_mismatch": "неверный формат",
    "date_parsing": "неверная дата, нужен формат ГГГГ-ММ-ДД",
    "date_from_datetime_parsing": "неверная дата, нужен формат ГГГГ-ММ-ДД",
    "int_parsing": "нужно целое число",
    "int_type": "нужно целое число",
    "int_from_float": "нужно целое число",
    "bool_parsing": "нужно true или false",
    "bool_type": "нужно true или false",
    "greater_than_equal": "должно быть не меньше {ge}",
    "greater_than": "должно быть больше {gt}",
    "less_than_equal": "должно быть не больше {le}",
    "enum": "допустимые значения: {expected}",
    "uuid_parsing": "некорректный идентификатор",
    "json_invalid": "некорректный JSON",
}


def _validation_message(error: dict) -> str:
    if template := VALIDATION_MESSAGES.get(error["type"]):
        try:
            return template.format(**error.get("ctx", {}))
        except (KeyError, IndexError):
            return template.split(" (")[0]
    message = str(error.get("msg", ""))
    if "email address" in message:
        return "некорректный email"
    return message.removeprefix("Value error, ")  # наши проверки (например, длина пароля) уже по-русски


def _field(error: dict) -> str:
    if error["type"] == "json_invalid":
        return ""
    location = list(error.get("loc", ()))
    if location and location[0] in ("body", "query", "path", "header", "cookie"):
        location = location[1:]
    return ".".join(str(part) for part in location)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Ошибки проверки входных данных в общем формате: читаемый detail + список полей."""
    errors = [{"field": _field(error), "message": _validation_message(error)} for error in exc.errors()]
    summary = "; ".join(f"{e['field']} — {e['message']}" if e["field"] else e["message"] for e in errors)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"code": "validation_error", "detail": f"Проверьте данные: {summary}", "errors": errors},
    )


# Встроенные ответы FastAPI/Starlette (неизвестный адрес, неподдерживаемый метод) — в общий формат
HTTP_ERRORS = {
    status.HTTP_404_NOT_FOUND: ("path_not_found", "Адрес не найден"),
    status.HTTP_405_METHOD_NOT_ALLOWED: ("method_not_allowed", "Метод не поддерживается для этого адреса"),
}


async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, detail = HTTP_ERRORS.get(exc.status_code, ("http_error", str(exc.detail)))
    return JSONResponse(
        status_code=exc.status_code, content={"code": code, "detail": detail}, headers=exc.headers
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
