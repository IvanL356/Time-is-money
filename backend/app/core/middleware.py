"""Сквозное для каждого HTTP-запроса: X-Request-ID, журнал запросов, заголовки безопасности,
единый ответ на непредвиденную ошибку.

Middleware «чистый» ASGI: не буферизует ответы (скачивание документа, фронтенд) и сохраняет
контекст запроса для всего, что выполняется внутри.
"""

import logging
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.context import new_request_id, reset_request_id, set_request_id

logger = logging.getLogger("app.request")

# Для всех ответов: не угадывать тип содержимого, не встраивать в чужие страницы, не передавать
# адрес страницы другим сайтам, не давать доступ к камере и геолокации
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
# Для ответов API: JSON не кэшируется и не исполняется как страница. Swagger (/docs) и фронтенд
# грузят скрипты — им строгая политика не подходит, поэтому она только под префиксом API
API_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
HSTS = "max-age=31536000; includeSubDomains"


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, api_prefix: str, hsts: bool) -> None:
        self.app, self.api_prefix, self.hsts = app, api_prefix, hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = new_request_id(Headers(scope=scope).get("x-request-id"))
        token = set_request_id(request_id)
        is_api = scope["path"].startswith(self.api_prefix + "/") if self.api_prefix else True
        started = time.perf_counter()
        status, response_started = 500, False

        async def send_with_headers(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status, response_started = message["status"], True
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in (SECURITY_HEADERS | (API_HEADERS if is_api else {})).items():
                    headers.setdefault(name, value)
                if self.hsts:
                    headers["Strict-Transport-Security"] = HSTS
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            # Непредвиденная ошибка: подробности — в лог, клиенту — общий формат и request_id,
            # по которому поддержка найдёт запись в логах
            logger.exception("Необработанная ошибка: %s %s", scope["method"], scope["path"])
            if not response_started:
                response = JSONResponse(
                    status_code=500,
                    content={
                        "code": "internal_error",
                        "detail": "Что-то пошло не так. Повторите позже — если не получится, сообщите номер "
                        f"запроса {request_id}",
                        "request_id": request_id,
                    },
                )
                await response(scope, receive, send_with_headers)
        finally:
            logger.info(
                "%s %s → %s",
                scope["method"],
                scope["path"],
                status,
                extra={
                    "method": scope["method"],
                    "path": scope["path"],  # без query: в нём бывает ИНН
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            reset_request_id(token)


class LegacyPathMiddleware:
    """Адреса фронтенда, собранного под прежний бэкенд: `/api/...` без версии и `/assistant/...`
    без префикса ведут на те же ручки под API_PREFIX (`/api/v1/...`). Ставится снаружи всех
    слоёв: контекст запроса, лимиты и Idempotency-Key уже видят настоящий адрес."""

    LEGACY_API = "/api"
    LEGACY_ASSISTANT = "/assistant"

    def __init__(self, app: ASGIApp, *, api_prefix: str) -> None:
        self.app, self.api_prefix = app, api_prefix

    def rewrite(self, path: str) -> str:
        prefix = self.api_prefix
        if not prefix or path == prefix or path.startswith(prefix + "/"):
            return path
        if path.startswith(self.LEGACY_ASSISTANT + "/"):
            return prefix + path
        if prefix != self.LEGACY_API and path.startswith(self.LEGACY_API + "/"):
            return prefix + path.removeprefix(self.LEGACY_API)
        return path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (path := self.rewrite(scope["path"])) != scope["path"]:
            scope = dict(scope, path=path, raw_path=path.encode())
        await self.app(scope, receive, send)
