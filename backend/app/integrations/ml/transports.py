"""Транспорт до локальной ИИ-модели.

Конверт (MLRequest/MLResponse) одинаковый для любого транспорта, меняется только доставка:

* file — бэкенд атомарно кладёт ``requests/<request_id>.json``, модель отвечает файлом
  ``responses/<request_id>.json``. Модель тоже должна писать атомарно: сначала ``*.tmp``,
  потом переименование в ``*.json``.
* http — ``POST {ML_HTTP_URL}/{task}`` с тем же конвертом в теле.
"""

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import anyio
import httpx
from pydantic import ValidationError

from app.integrations.ml.config import MLTransportKind, ml_settings
from app.integrations.ml.contracts import MLRequest, MLResponse, MLResponseStatus, MLTask
from app.integrations.ml.errors import MLBadResponse, MLUnavailable

logger = logging.getLogger(__name__)


class MLTransport(Protocol):
    async def exchange(self, task: MLTask, payload: dict[str, Any]) -> dict[str, Any]: ...


def _new_request(task: MLTask, payload: dict[str, Any]) -> MLRequest:
    return MLRequest(request_id=uuid.uuid4().hex, task=task, created_at=datetime.now(UTC), payload=payload)


def _unwrap(request: MLRequest, response: MLResponse) -> dict[str, Any]:
    if response.request_id != request.request_id:
        logger.warning("ML: ответ на чужой запрос %s вместо %s", response.request_id, request.request_id)
        raise MLBadResponse()
    if response.status == MLResponseStatus.ERROR or response.payload is None:
        logger.warning("ML: ошибка модели на %s (%s): %s", request.task, request.request_id, response.error)
        raise MLBadResponse()
    return response.payload


class FileTransport:
    def __init__(self, exchange_dir: Path, timeout: float, poll_interval: float, keep_files: bool) -> None:
        self.requests_dir = anyio.Path(exchange_dir / "requests")
        self.responses_dir = anyio.Path(exchange_dir / "responses")
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.keep_files = keep_files

    async def exchange(self, task: MLTask, payload: dict[str, Any]) -> dict[str, Any]:
        request = _new_request(task, payload)
        request_path = self.requests_dir / f"{request.request_id}.json"
        response_path = self.responses_dir / f"{request.request_id}.json"

        try:
            await self.requests_dir.mkdir(parents=True, exist_ok=True)
            await self.responses_dir.mkdir(parents=True, exist_ok=True)
            await _write_atomic(request_path, request.model_dump_json(indent=2))
        except OSError as exc:  # нет прав на папку обмена и т. п. — как недоступная модель: запасной ответ
            logger.warning("ML: папка обмена %s недоступна для записи: %s", self.requests_dir, exc)
            raise MLUnavailable() from exc
        try:
            with anyio.fail_after(self.timeout):
                response = await self._wait_for_response(response_path)
        except TimeoutError as exc:
            logger.warning("ML: нет ответа на %s (%s) за %s с", task, request.request_id, self.timeout)
            raise MLUnavailable() from exc
        finally:
            if not self.keep_files:
                await _unlink_quietly(request_path)
                await _unlink_quietly(response_path)
        return _unwrap(request, response)

    async def _wait_for_response(self, path: anyio.Path) -> MLResponse:
        while True:
            if await path.exists():
                try:
                    raw = json.loads(await path.read_text(encoding="utf-8-sig"))  # BOM допускаем
                except (OSError, json.JSONDecodeError):
                    pass  # файл ещё дописывается или занят процессом модели — ждём дальше
                else:
                    try:
                        return MLResponse.model_validate(raw)
                    except ValidationError as exc:
                        logger.warning("ML: ответ не по контракту %s: %s", path.name, exc)
                        raise MLBadResponse() from exc
            await anyio.sleep(self.poll_interval)


async def _write_atomic(path: anyio.Path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    await tmp.write_text(text, encoding="utf-8")
    await tmp.replace(path)


async def _unlink_quietly(path: anyio.Path) -> None:
    try:
        await path.unlink(missing_ok=True)
    except OSError:
        logger.warning("ML: не удалось удалить %s", path)


class HttpTransport:
    def __init__(self, base_url: str, timeout: float, api_key: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async def exchange(self, task: MLTask, payload: dict[str, Any]) -> dict[str, Any]:
        request = _new_request(task, payload)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, headers=self.headers) as client:
                response = await client.post(f"{self.base_url}/{task}", json=request.model_dump(mode="json"))
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # Тело ответа — в лог: по нему видно, какое поле модель не приняла (например, 422)
            logger.warning(
                "ML: %s на %s (%s): %s",
                exc.response.status_code,
                task,
                request.request_id,
                exc.response.text[:500],
            )
            raise MLUnavailable() from exc
        except httpx.HTTPError as exc:
            logger.warning("ML: HTTP-ошибка на %s (%s): %s", task, request.request_id, exc)
            raise MLUnavailable() from exc
        try:
            return _unwrap(request, MLResponse.model_validate_json(response.content))
        except ValidationError as exc:
            raise MLBadResponse() from exc


def get_transport(timeout: float | None = None) -> MLTransport:
    """timeout — своё время ожидания для задачи (объяснение решения ждём меньше, чем чат)."""
    timeout = timeout or ml_settings.ML_TIMEOUT_SECONDS
    if ml_settings.ML_TRANSPORT == MLTransportKind.HTTP:
        if not ml_settings.ML_HTTP_URL:
            raise RuntimeError("ML_TRANSPORT=http, но ML_HTTP_URL не задан")
        return HttpTransport(ml_settings.ML_HTTP_URL, timeout, ml_settings.ML_API_KEY)
    return FileTransport(
        ml_settings.ML_EXCHANGE_DIR,
        timeout,
        ml_settings.ML_POLL_INTERVAL_SECONDS,
        ml_settings.ML_KEEP_EXCHANGE_FILES,
    )
