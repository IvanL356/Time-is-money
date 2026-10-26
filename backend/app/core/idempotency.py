"""Idempotency-Key: повтор изменяющего запроса не выполняет действие второй раз.

Клиент передаёт в POST, PATCH или DELETE заголовок Idempotency-Key (до 128 видимых символов,
например UUID). Первый запрос выполняется, его ответ сохраняется; повтор с тем же ключом получает
сохранённый ответ с заголовком Idempotency-Replayed: true — вторая заявка не создаётся, переход
не выполняется дважды, даже если первый ответ потерялся в сети.

- Ключ действует в пределах пользователя и IDEMPOTENCY_TTL_HOURS часов.
- Тот же ключ с другим запросом (метод, адрес, тело) — 422 idempotency_key_reused.
- Повтор, пока первый запрос ещё выполняется, — 409 idempotency_in_progress с Retry-After.
- Ответы 5xx и 429 не сохраняются: такой запрос можно повторить с тем же ключом.
- Без заголовка поведение обычное.
"""

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import DateTime, Index, SmallInteger, String, delete, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.database import CoreBase, CoreSessionFactory, JsonType, utcnow
from app.core.rate_limit import WRITE_METHODS, UserResolver


class IdempotencyKey(CoreBase):
    __tablename__ = "idempotency_keys"
    __table_args__ = (Index("idempotency_keys_expires_at_idx", "expires_at"),)  # очистка старых

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # без внешнего ключа: core не знает модулей
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))  # sha256 метода, пути и тела
    status_code: Mapped[int | None] = mapped_column(SmallInteger)  # пусто, пока запрос выполняется
    response_body: Mapped[dict | None] = mapped_column(JsonType)
    response_headers: Mapped[dict | None] = mapped_column(JsonType)  # ETag, Location, Content-Type
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IdempotencyConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    IDEMPOTENCY_TTL_HOURS: int = Field(default=24, ge=1, description="Сколько хранится ответ по ключу")


idempotency_settings = IdempotencyConfig()

KEY_FORMAT = re.compile(r"[\x21-\x7e]{1,128}")
# Запрос «выполняется» дольше — процесс, видимо, упал: ключ можно использовать снова
IN_PROGRESS_TIMEOUT = timedelta(seconds=60)
REPLAYED_HEADERS = ("content-type", "etag", "location")


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite отдаёт время без пояса


def _error(status: int, code: str, detail: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "detail": detail}, headers=headers)


async def _read_body(receive: Receive) -> bytes:
    chunks, more = [], True
    while more:
        message = await receive()
        chunks.append(message.get("body", b""))
        more = message.get("more_body", False)
    return b"".join(chunks)


class IdempotencyMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        api_prefix: str,
        resolve_user: UserResolver,
        session_factory: async_sessionmaker[AsyncSession] = CoreSessionFactory,
    ) -> None:
        self.app, self.api_prefix, self.resolve_user = app, api_prefix, resolve_user
        self.session_factory = session_factory

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # lifespan и websocket — без заголовков: пропускаем как есть (иначе не запустится lifespan)
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        key = headers.get("idempotency-key")
        if (
            key is None
            or scope["method"] not in WRITE_METHODS
            or not scope["path"].startswith(self.api_prefix)
        ):
            await self.app(scope, receive, send)
            return
        if not KEY_FORMAT.fullmatch(key):
            response = _error(
                400, "invalid_idempotency_key", "Idempotency-Key — до 128 видимых символов, например UUID"
            )
            await response(scope, receive, send)
            return
        user_id = self.resolve_user(headers.get("authorization"))
        if user_id is None:  # без входа ответит сама ручка (401) — сохранять нечего
            await self.app(scope, receive, send)
            return

        body = await _read_body(receive)
        request = f"{scope['method']}\n{scope['path']}\n{scope.get('query_string', b'').decode()}\n".encode()
        request_hash = hashlib.sha256(request + body).hexdigest()
        stored = await self._begin(user_id, key, request_hash)
        if stored is not None:
            await stored(scope, receive, send)
            return

        sent = False

        async def replay_body() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        # Ответ сначала сохраняется и только потом уходит клиенту: иначе быстрый повтор успел бы
        # прийти раньше, чем сохранится результат, и получил бы «ещё выполняется»
        messages: list[Message] = []

        async def capture(message: Message) -> None:
            messages.append(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                start = messages[0]
                raw = Headers(raw=start.get("headers", []))
                body_bytes = b"".join(
                    m.get("body", b"") for m in messages if m["type"] == "http.response.body"
                )
                saved = {name: raw[name] for name in REPLAYED_HEADERS if name in raw}
                await self._finish(user_id, key, start["status"], saved, body_bytes)
                for queued in messages:
                    await send(queued)
                messages.clear()

        try:
            await self.app(scope, replay_body, capture)
        except BaseException:
            await self._forget(user_id, key)
            raise
        if messages:  # ответ так и не завершился — сохранять нечего
            await self._forget(user_id, key)
            for queued in messages:
                await send(queued)

    async def _begin(self, user_id: uuid.UUID, key: str, request_hash: str) -> Response | None:
        """None — запрос новый, выполняем; иначе — готовый ответ (сохранённый или ошибка)."""
        now = utcnow()
        async with self.session_factory() as session:
            row = await session.get(IdempotencyKey, (user_id, key))
            if row is not None and (
                _utc(row.expires_at) <= now
                or (row.status_code is None and _utc(row.created_at) < now - IN_PROGRESS_TIMEOUT)
            ):
                await session.delete(row)
                await session.flush()
                row = None
            if row is None:
                ttl = timedelta(hours=idempotency_settings.IDEMPOTENCY_TTL_HOURS)
                session.add(
                    IdempotencyKey(
                        user_id=user_id,
                        key=key,
                        request_hash=request_hash,
                        created_at=now,
                        expires_at=now + ttl,
                    )
                )
                try:
                    await session.commit()
                    return None
                except IntegrityError:  # такой же запрос пришёл параллельно и успел первым
                    await session.rollback()
                    row = await session.get(IdempotencyKey, (user_id, key))
                    if row is None:
                        return _in_progress()
        if row.request_hash != request_hash:
            return _error(
                422,
                "idempotency_key_reused",
                "Этот Idempotency-Key уже был у другого запроса — для нового действия нужен новый ключ",
            )
        if row.status_code is None:
            return _in_progress()
        content = (
            b"" if row.response_body is None else json.dumps(row.response_body, ensure_ascii=False).encode()
        )
        return Response(
            content=content,
            status_code=row.status_code,
            headers={**(row.response_headers or {}), "Idempotency-Replayed": "true"},
        )

    async def _finish(
        self, user_id: uuid.UUID, key: str, status: int | None, headers: dict, body: bytes
    ) -> None:
        if status is None or status >= 500 or status == 429:
            await self._forget(user_id, key)  # сбой или лимит — запрос можно повторить с тем же ключом
            return
        try:
            parsed = json.loads(body) if body else None
        except ValueError:
            await self._forget(user_id, key)  # не JSON — точно повторить не сможем, не сохраняем
            return
        async with self.session_factory() as session:
            row = await session.get(IdempotencyKey, (user_id, key))
            if row is not None:
                row.status_code, row.response_body, row.response_headers = status, parsed, headers
                await session.commit()

    async def _forget(self, user_id: uuid.UUID, key: str) -> None:
        async with self.session_factory() as session:
            if (row := await session.get(IdempotencyKey, (user_id, key))) is not None:
                await session.delete(row)
                await session.commit()


async def purge_expired(session_factory: async_sessionmaker[AsyncSession] = CoreSessionFactory) -> int:
    """Удалить ключи, срок которых истёк, — воркер вызывает это периодически."""
    async with session_factory() as session:
        result = await session.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at <= utcnow()))
        await session.commit()
        return result.rowcount


def _in_progress() -> JSONResponse:
    return _error(
        409,
        "idempotency_in_progress",
        "Запрос с этим Idempotency-Key ещё выполняется — повторите через секунду",
        {"Retry-After": "1"},
    )
