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
from app.modules.consultations.application.agents import get_agent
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
                # Обработанный запрос больше не открываем: на Windows открытый файл не удалить,
                # и бэкенд оставил бы его в очереди (файл назван по request_id)
                if path.stem in seen:
                    continue
                try:
                    request = json.loads(path.read_text(encoding="utf-8"))
                except OSError:
                    continue  # бэкенд как раз удаляет файл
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


async def test_chat_through_model(guest: AsyncClient, tmp_path: Path):
    # Ответ сервиса ai/ (POST /chat): помимо текста — стадия сбора, чего не хватает, сведения о бизнесе
    reply = {
        "content": "По указанным параметрам в каталоге найдены варианты.",
        "extracted": {
            "amount": 2_000_000,
            "term_months": 24,
            "purpose": "equipment",
            "has_collateral": False,
        },
        "business": {"legal_form": "ooo", "industry": "строительство", "annual_revenue": 27_000_000},
        "stage": "ready",
        "missing_fields": [],
        "unknown_fields": ["collateral"],
        "goal": "купить станок",
        "catalog": {"status": "ok", "products": []},  # внутреннее поле модели — бэкенду не нужно
        "assistant_backend": "local",
    }
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path))
    try:
        chat = (await guest.post("/assistant/chats", json={"company_id": "build"})).json()
        async with FakeModel(tmp_path, ok(reply)) as model:
            resp = await guest.post(
                f"/assistant/chats/{chat['id']}/messages", json={"content": "Нужен станок за 2 млн"}
            )
    finally:
        app.dependency_overrides.pop(get_agent)

    assert resp.status_code == 200
    message = resp.json()["assistant_message"]
    assert message["content"] == reply["content"]
    payload = message["payload"]
    assert payload["agent"] == "ml_model"
    assert payload["extracted"]["purpose"] == "Оборудование и транспорт"
    assert payload["decision"] == {"missing": [], "unknown": ["есть ли залог"]}
    assert "catalog" not in payload
    assert {item["product"]["slug"] for item in payload["recommendations"]["items"]} >= {"leasing"}

    sent = model.received[0]["payload"]
    assert sent["messages"][-1] == {"role": "user", "content": "Нужен станок за 2 млн"}
    assert sent["context"]["strategy"] is None
    # В модель уходит только нужное для ответа: без идентификаторов и кода компании
    context = sent["context"]["company"]
    assert set(context) == {
        "name",
        "legal_form",
        "activity",
        "business_age_months",
        "annual_revenue",
        "business_size",
        "finances",
        "recommended_strategy",
    }
    assert (context["name"], context["activity"], context["business_age_months"]) == (
        "ООО «СтройДом»",
        "Строительство и ремонт",
        64,
    )


async def test_chat_without_company_uses_business_from_dialogue(guest: AsyncClient, tmp_path: Path):
    """Чат на странице ассистента — без компании: что гость рассказал о бизнесе, то и проверяем."""
    reply = {
        "content": "Подобрал варианты.",
        "extracted": {
            "amount": 1_000_000,
            "term_months": 12,
            "purpose": "working_capital",
            "has_collateral": False,
        },
        "business": {
            "legal_form": "ip",
            "industry": "торговля",
            "annual_revenue": 2_000_000,
            "business_age_months": 4,
        },
        "stage": "ready",
    }
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path))
    try:
        chat = (await guest.post("/assistant/chats", json={})).json()
        async with FakeModel(tmp_path, ok(reply)) as model:
            resp = await guest.post(
                f"/assistant/chats/{chat['id']}/messages", json={"content": "Нужен 1 млн"}
            )
    finally:
        app.dependency_overrides.pop(get_agent)

    assert model.received[0]["payload"]["context"]["company"] is None
    payload = resp.json()["assistant_message"]["payload"]
    assert payload["business"] == {
        "legal_form": "ip",
        "industry": "торговля",
        "annual_revenue": 2_000_000,
        "business_age_months": 4,
    }
    rejected = {r["name"]: r["reasons"] for r in payload["recommendations"]["rejected"]}
    # Выручка 2 млн в год — меньше требования оборотного кредита; стаж 4 мес. — меньше полугода
    assert "Нужна годовая выручка от 3 000 000 ₽" in rejected["Оборотный кредит"]
    assert "Бизнес должен работать от 6 мес." in rejected["Оборотный кредит"]
    assert [item["product"]["slug"] for item in payload["recommendations"]["items"]] == ["express"]


async def test_strategy_reaches_model(guest: AsyncClient, tmp_path: Path):
    reply = {
        "content": "Совет от модели",
        "extracted": {"amount": None, "term_months": None, "purpose": None},
        "stage": "strategy",
    }
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path))
    try:
        chat = (await guest.post("/assistant/chats", json={"company_id": "shop"})).json()
        async with FakeModel(tmp_path, ok(reply)) as model:
            resp = await guest.post(
                f"/assistant/chats/{chat['id']}/strategy", json={"strategy": "profitability"}
            )
    finally:
        app.dependency_overrides.pop(get_agent)

    assert resp.json()["assistant_message"]["content"] == "Совет от модели"
    sent = model.received[0]["payload"]
    assert sent["messages"][-1] == {"role": "user", "content": "Выбираю стратегию «Выйти в плюс»"}
    assert sent["context"]["strategy"] == "profitability"
    context = sent["context"]["company"]
    assert context["activity"] == "Розничная торговля"
    assert context["recommended_strategy"] == "profitability"
    assert [month["month"] for month in context["finances"]][-1] == "2026-03-01"
    assert len(context["finances"]) == 6
    assert set(context["finances"][0]) == {"month", "revenue", "profit", "pmkm"}


async def test_broken_model_reply_is_bad_gateway(guest: AsyncClient, tmp_path: Path):
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path))
    try:
        chat = (await guest.post("/assistant/chats", json={})).json()
        async with FakeModel(tmp_path, ok({"content": "", "extracted": {"purpose": "crypto"}})):
            resp = await guest.post(f"/assistant/chats/{chat['id']}/messages", json={"content": "Привет"})
    finally:
        app.dependency_overrides.pop(get_agent)
    assert (resp.status_code, resp.json()["code"]) == (502, "ml_bad_response")


async def test_chat_survives_model_outage(guest: AsyncClient, tmp_path: Path):
    app.dependency_overrides[get_agent] = lambda: ModelAgent(make_transport(tmp_path, timeout=0.2))
    try:
        chat = (await guest.post("/assistant/chats", json={})).json()
        url = f"/assistant/chats/{chat['id']}/messages"
        resp = await guest.post(url, json={"content": "Привет"})
    finally:
        app.dependency_overrides.pop(get_agent)

    assert resp.status_code == 502
    assert resp.json()["code"] == "ml_unavailable"
    # Сообщение пользователя сохранено — после восстановления модели его можно повторить
    history = (await guest.get(url)).json()
    assert [m["role"] for m in history] == ["user"]
