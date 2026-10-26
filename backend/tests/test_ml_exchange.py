import asyncio
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse, MLUnavailable
from app.integrations.ml.transports import FileTransport
from app.main import app
from app.modules.consultations.application.agents import FALLBACK_NOTE, FallbackAgent, get_agent
from app.modules.consultations.domain.stub_agent import StubAgent
from app.modules.consultations.infrastructure.model_agent import ModelAgent

Handler = Callable[[dict], dict | None]


class FakeModel:
    """Процесс модели по файловому протоколу: читает requests/*.json, пишет responses/<id>.json."""

    def __init__(self, exchange_dir: Path, handler: Handler) -> None:
        self.requests_dir = exchange_dir / "requests"
        self.responses_dir = exchange_dir / "responses"
        self.handler = handler
        self.received: list[dict] = []
        self._stop = threading.Event()

    def _run(self) -> None:
        seen: set[str] = set()
        while not self._stop.is_set():
            for path in sorted(self.requests_dir.glob("*.json")) if self.requests_dir.exists() else []:
                try:
                    request = json.loads(path.read_text(encoding="utf-8"))
                except OSError:
                    continue  # бэкенд как раз удаляет файл
                if request["request_id"] in seen:
                    continue
                seen.add(request["request_id"])
                self.received.append(request)
                if (response := self.handler(request)) is not None:
                    tmp = self.responses_dir / f"{request['request_id']}.tmp"
                    tmp.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(self.responses_dir / f"{request['request_id']}.json")
            time.sleep(0.01)

    async def __aenter__(self) -> "FakeModel":
        self._task = asyncio.create_task(asyncio.to_thread(self._run))
        return self

    async def __aexit__(self, *_) -> None:
        self._stop.set()
        await self._task


def ok(payload: dict) -> Handler:
    return lambda request: {"request_id": request["request_id"], "status": "ok", "payload": payload}


def make_transport(exchange_dir: Path, timeout: float = 5.0) -> FileTransport:
    return FileTransport(exchange_dir, timeout=timeout, poll_interval=0.01, keep_files=False)


def leftover_files(exchange_dir: Path) -> list[str]:
    return [p.name for p in exchange_dir.rglob("*") if p.is_file()]


async def test_file_exchange_roundtrip(tmp_path: Path):
    def echo(request: dict) -> dict:
        return {"request_id": request["request_id"], "payload": {"echo": request["payload"]["x"]}}

    async with FakeModel(tmp_path, echo) as model:
        result = await make_transport(tmp_path).exchange(MLTask.CHAT, {"x": 42})

    assert result == {"echo": 42}
    assert model.received[0]["task"] == "chat"
    assert leftover_files(tmp_path) == []


async def test_file_exchange_timeout(tmp_path: Path):
    with pytest.raises(MLUnavailable):
        await make_transport(tmp_path, timeout=0.2).exchange(MLTask.CHAT, {})
    assert leftover_files(tmp_path) == [], "необработанный запрос не должен оставаться в очереди"


async def test_unwritable_exchange_dir_is_unavailable_model(tmp_path: Path):
    """Нет прав на папку обмена (на Linux — папка, созданная Docker от root) — модель «недоступна»:
    дальше сработает запасной ответ, а не 500."""
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("файл на месте папки")
    with pytest.raises(MLUnavailable):
        await make_transport(blocker).exchange(MLTask.CHAT, {})


async def test_file_exchange_model_error(tmp_path: Path):
    def fail(request: dict) -> dict:
        return {"request_id": request["request_id"], "status": "error", "error": "CUDA out of memory"}

    async with FakeModel(tmp_path, fail):
        with pytest.raises(MLBadResponse):
            await make_transport(tmp_path).exchange(MLTask.CHAT, {})


async def test_file_exchange_broken_contract_fails_fast(tmp_path: Path):
    started = time.monotonic()
    async with FakeModel(tmp_path, lambda _: {"answer": "без request_id"}):
        with pytest.raises(MLBadResponse):
            await make_transport(tmp_path, timeout=5).exchange(MLTask.CHAT, {})
    assert time.monotonic() - started < 2, "кривой ответ — сразу ошибка, а не ожидание таймаута"


async def test_chat_through_model(demo_client: AsyncClient, companies: dict, tmp_path: Path):
    reply = {
        "content": "Для оборудования лучше всего подойдёт лизинг.",
        "extracted": {"amount": 2_000_000, "term_months": 24, "purpose": "equipment"},
    }
    company = companies["ООО «СтройДом»"]
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path))
    try:
        chat = (await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})).json()
        async with FakeModel(tmp_path, ok(reply)) as model:
            resp = await demo_client.post(
                f"/api/v1/consultations/{chat['id']}/messages", json={"content": "Нужен станок за 2 млн"}
            )
    finally:
        app.dependency_overrides.pop(get_agent)

    assert resp.status_code == 200
    message = resp.json()["assistant_message"]
    assert message["content"] == reply["content"]
    assert message["payload"]["agent"] == "ml_model"
    assert message["payload"]["recommendations"]["items"]

    sent = model.received[0]["payload"]
    assert sent["messages"][-1] == {"role": "user", "content": "Нужен станок за 2 млн"}
    assert sent["context"]["strategy"] is None
    # В модель уходит только нужное для ответа: без идентификаторов
    context = sent["context"]["company"]
    assert set(context) == {
        "name",
        "legal_form",
        "activity",
        "annual_revenue",
        "finances",
        "recommended_strategy",
    }
    assert (context["name"], context["activity"]) == ("ООО «СтройДом»", "Строительство")


async def test_strategy_reaches_model(demo_client: AsyncClient, companies: dict, tmp_path: Path):
    reply = {
        "content": "Совет от модели",
        "extracted": {"amount": None, "term_months": None, "purpose": None},
    }
    company = companies["Магазин «Уют»"]
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path))
    try:
        chat = (await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})).json()
        async with FakeModel(tmp_path, ok(reply)) as model:
            resp = await demo_client.post(
                f"/api/v1/consultations/{chat['id']}/strategy", json={"strategy": "profitability"}
            )
    finally:
        app.dependency_overrides.pop(get_agent)

    assert resp.json()["assistant_message"]["content"] == "Совет от модели"
    sent = model.received[0]["payload"]
    assert sent["messages"][-1] == {"role": "user", "content": "Выбираю стратегию «Выйти в плюс»"}
    assert sent["context"]["strategy"] == "profitability"
    context = sent["context"]["company"]
    assert context["activity"] == "Розничная торговля товарами для дома"
    assert context["recommended_strategy"] == "profitability"
    assert [month["month"] for month in context["finances"]][-1] == "2026-09-01"
    assert len(context["finances"]) == 6
    assert set(context["finances"][0]) == {"month", "revenue", "profit", "pmkm"}


async def test_chat_survives_model_outage(auth_client: AsyncClient, tmp_path: Path):
    """Модель не ответила — отвечает встроенный ассистент, а не ошибка 502 (как с ASSISTANT_BACKEND=ml)."""
    app.dependency_overrides[get_agent] = lambda: FallbackAgent(
        ModelAgent(make_transport(tmp_path, timeout=0.2)), StubAgent()
    )
    try:
        chat = (await auth_client.post("/api/v1/consultations", json={})).json()
        url = f"/api/v1/consultations/{chat['id']}/messages"
        resp = await auth_client.post(url, json={"content": "Нужно 2 млн на оборудование на 2 года"})
    finally:
        app.dependency_overrides.pop(get_agent)

    assert resp.status_code == 200
    answer = resp.json()["assistant_message"]
    assert answer["content"].startswith(FALLBACK_NOTE)
    assert answer["payload"]["fallback"] is True and answer["payload"]["agent"] == "stub_v0_fallback"
    assert answer["payload"]["extracted"]["amount"] == 2_000_000, "встроенный ассистент понял параметры"
    history = (await auth_client.get(url)).json()
    assert [m["role"] for m in history] == ["user", "assistant"]
