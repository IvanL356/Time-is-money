"""Ограничение частоты запросов: подбор пароля и шквал запросов не кладут сервис.

Токен-бакеты в памяти процесса: вход и регистрация — с одного адреса, изменения и чтение —
на пользователя (без входа — на адрес). Превышение — 429 rate_limited с заголовком Retry-After.
При нескольких экземплярах API лимит считается в каждом отдельно — для продакшена его держит
шлюз или Redis (docs/roadmap.md).
"""

import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# По заголовку Authorization — id пользователя без обращения к БД; None — без входа или токен плохой
UserResolver = Callable[[str | None], uuid.UUID | None]


class RateLimitConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MINUTE: int = Field(
        default=10, ge=1, description="Вход и регистрация с одного адреса"
    )
    RATE_LIMIT_WRITE_PER_MINUTE: int = Field(default=60, ge=1, description="Изменения на пользователя")
    RATE_LIMIT_READ_PER_MINUTE: int = Field(default=600, ge=1, description="Чтение на пользователя")


rate_limit_settings = RateLimitConfig()


@dataclass
class _Bucket:
    tokens: float
    updated: float


class TokenBuckets:
    """limit запросов за минуту с запасом на всплеск: бакет на limit токенов, пополняется равномерно."""

    MAX_KEYS = 50_000  # больше — забываем полные бакеты: память не растёт от перебора адресов

    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.capacity, self.rate, self.clock = float(limit), limit / 60, clock
        self._buckets: dict[str, _Bucket] = {}

    def take(self, key: str) -> float:
        """0 — запрос пропускаем; иначе — через сколько секунд появится токен."""
        now = self.clock()
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= self.MAX_KEYS:
                self._forget_full(now)
            bucket = self._buckets[key] = _Bucket(self.capacity, now)
        bucket.tokens = min(self.capacity, bucket.tokens + (now - bucket.updated) * self.rate)
        bucket.updated = now
        if bucket.tokens >= 1:
            bucket.tokens -= 1
            return 0.0
        return (1 - bucket.tokens) / self.rate

    def _forget_full(self, now: float) -> None:
        for key, bucket in list(self._buckets.items()):
            if bucket.tokens + (now - bucket.updated) * self.rate >= self.capacity:
                del self._buckets[key]


class RateLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        api_prefix: str,
        resolve_user: UserResolver,
        settings: RateLimitConfig = rate_limit_settings,
    ) -> None:
        self.app, self.api_prefix, self.resolve_user = app, api_prefix, resolve_user
        self.auth_paths = {f"{api_prefix}/auth/login", f"{api_prefix}/auth/register"}
        self.auth = TokenBuckets(settings.RATE_LIMIT_AUTH_PER_MINUTE)
        self.write = TokenBuckets(settings.RATE_LIMIT_WRITE_PER_MINUTE)
        self.read = TokenBuckets(settings.RATE_LIMIT_READ_PER_MINUTE)

    def _bucket(self, scope: Scope) -> tuple[TokenBuckets, str]:
        client = scope.get("client")
        address = f"ip:{client[0] if client else 'unknown'}"
        method = scope["method"]
        if method == "POST" and scope["path"] in self.auth_paths:
            return self.auth, address
        user = self.resolve_user(Headers(scope=scope).get("authorization"))
        return (self.write if method in WRITE_METHODS else self.read), (f"user:{user}" if user else address)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] == "OPTIONS"
            or not scope["path"].startswith(self.api_prefix)
        ):
            await self.app(scope, receive, send)
            return
        buckets, key = self._bucket(scope)
        if wait := buckets.take(key):
            seconds = max(1, math.ceil(wait))
            response = JSONResponse(
                status_code=429,
                content={
                    "code": "rate_limited",
                    "detail": f"Слишком много запросов — повторите через {seconds} с",
                },
                headers={"Retry-After": str(seconds)},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
