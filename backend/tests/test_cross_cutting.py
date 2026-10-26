"""Сквозное: X-Request-ID, заголовки безопасности, единый ответ 500, лимит частоты, Idempotency-Key,
JSON-логи, «что дальше» в заявке."""

import json
import logging
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app import main
from app.core import rate_limit
from app.core.context import reset_request_id, set_request_id
from app.core.database import CoreSessionFactory
from app.core.idempotency import IdempotencyKey, IdempotencyMiddleware
from app.core.logging import JsonFormatter
from app.modules.catalog.application import services as catalog
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_applications import S1, company_id

PASSWORD = os.environ["DEMO_USER_PASSWORD"]


@pytest.fixture
async def owner(client: AsyncClient):
    async with await login(client, f"owner@{TEST_DOMAIN}", PASSWORD) as c:
        yield c


# --- Контекст запроса и заголовки ----------------------------------------------------------------


async def test_request_id_is_returned_and_kept(client: AsyncClient):
    resp = await client.get("/api/v1/credits/products")
    assert len(resp.headers["X-Request-ID"]) == 32, "без своего номера — новый"
    resp = await client.get("/api/v1/credits/products", headers={"X-Request-ID": "front-42"})
    assert resp.headers["X-Request-ID"] == "front-42"
    bad = "id with spaces; " + "x" * 80
    resp = await client.get("/api/v1/credits/products", headers={"X-Request-ID": bad})
    assert resp.headers["X-Request-ID"] != bad, "небезопасный для логов номер не берём"


async def test_security_headers(client: AsyncClient):
    api = await client.get("/api/v1/credits/products")
    assert api.headers["X-Content-Type-Options"] == "nosniff"
    assert api.headers["X-Frame-Options"] == "DENY"
    assert api.headers["Referrer-Policy"] == "no-referrer"
    assert api.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in api.headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" not in api.headers, "HSTS — только на сервере за TLS"
    docs = await client.get("/docs")
    assert "Content-Security-Policy" not in docs.headers, (
        "Swagger грузит скрипты — строгая политика только у API"
    )
    assert docs.headers["X-Content-Type-Options"] == "nosniff"


async def test_unexpected_error_has_common_format(client: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    async def broken(*_args, **_kwargs):
        raise RuntimeError("секретная подробность")

    monkeypatch.setattr(catalog, "list_products", broken)
    resp = await client.get("/api/v1/credits/products", headers={"X-Request-ID": "trace-500"})
    assert resp.status_code == 500
    body = resp.json()
    assert (body["code"], body["request_id"]) == ("internal_error", "trace-500")
    assert "trace-500" in body["detail"] and "секретная" not in body["detail"]
    assert resp.headers["X-Request-ID"] == "trace-500"


def test_json_log_line_has_request_id_and_fields():
    record = logging.LogRecord("app.request", logging.INFO, __file__, 1, "GET %s", ("/x",), None)
    record.status, record.duration_ms = 200, 1.5
    token = set_request_id("req-1")
    try:
        line = json.loads(JsonFormatter().format(record))
    finally:
        reset_request_id(token)
    assert (line["message"], line["request_id"], line["status"], line["duration_ms"]) == (
        "GET /x",
        "req-1",
        200,
        1.5,
    )
    assert line["level"] == "INFO" and line["ts"].endswith("+00:00")


# --- Лимит частоты ---------------------------------------------------------------------------------


async def test_rate_limit_on_login(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(rate_limit.rate_limit_settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(rate_limit.rate_limit_settings, "RATE_LIMIT_AUTH_PER_MINUTE", 2)
    async with AsyncClient(transport=ASGITransport(app=main.create_app()), base_url="http://test") as limited:
        wrong = {"username": f"owner@{TEST_DOMAIN}", "password": "не тот пароль"}
        statuses = [(await limited.post("/api/v1/auth/login", data=wrong)).status_code for _ in range(3)]
        assert statuses == [401, 401, 429], "подбор пароля упирается в лимит"
        resp = await limited.post("/api/v1/auth/login", data=wrong)
        assert resp.json()["code"] == "rate_limited" and int(resp.headers["Retry-After"]) >= 1
        assert (await limited.get("/api/v1/credits/products")).status_code == 200, "чтение — свой лимит"


def test_token_bucket_refills():
    now = [0.0]
    buckets = rate_limit.TokenBuckets(limit=60, clock=lambda: now[0])  # токен в секунду
    assert all(buckets.take("k") == 0 for _ in range(60))
    assert buckets.take("k") == pytest.approx(1.0)
    now[0] += 1
    assert buckets.take("k") == 0 and buckets.take("other") == 0


# --- Idempotency-Key -------------------------------------------------------------------------------


async def test_idempotent_draft_and_submit(owner: AsyncClient):
    url = f"/api/v1/companies/{await company_id(owner, 'ООО «Северный Хлеб»')}/applications"
    before = len((await owner.get(url)).json())
    headers = {"Idempotency-Key": "draft-7f3a-0001"}
    first = await owner.post(url, json=S1, headers=headers)
    again = await owner.post(url, json=S1, headers=headers)
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json()["id"] == first.json()["id"], "повтор не создал второй черновик"
    assert again.headers["Idempotency-Replayed"] == "true" and "Idempotency-Replayed" not in first.headers
    assert again.headers["ETag"] == first.headers["ETag"]
    assert len((await owner.get(url)).json()) == before + 1

    resp = await owner.post(url, json=S1 | {"amount": 6_000_000}, headers=headers)
    assert (resp.status_code, resp.json()["code"]) == (422, "idempotency_key_reused")

    submit = f"/api/v1/applications/{first.json()['id']}/submit"
    done = await owner.post(submit, headers={"Idempotency-Key": "submit-7f3a-0001"})
    replay = await owner.post(submit, headers={"Idempotency-Key": "submit-7f3a-0001"})
    assert done.status_code == replay.status_code == 200
    assert replay.json()["status"]["code"] == done.json()["status"]["code"] == "pre_approved"
    plain = await owner.post(submit)
    assert (plain.status_code, plain.json()["code"]) == (409, "invalid_transition"), (
        "без ключа — обычный повтор"
    )


async def test_idempotency_key_rules(owner: AsyncClient, client: AsyncClient):
    resp = await owner.post("/api/v1/notifications/read-all", headers={"Idempotency-Key": "a b"})
    assert (resp.status_code, resp.json()["code"]) == (400, "invalid_idempotency_key")
    resp = await client.post("/api/v1/notifications/read-all", headers={"Idempotency-Key": "anon-1"})
    assert resp.status_code == 401, "без входа ключ не сохраняется — отвечает сама ручка"
    resp = await owner.get("/api/v1/notifications", headers={"Idempotency-Key": "get-1"})
    assert "Idempotency-Replayed" not in resp.headers, "чтение не меняет данные — ключ не нужен"


async def test_idempotent_response_is_saved_before_it_is_sent():
    """Найдено в docker compose: ответ уходил клиенту раньше, чем сохранялся, и быстрый повтор
    получал 409 «ещё выполняется». Теперь к моменту отправки ответ уже в БД."""
    user_id = uuid.uuid4()

    async def endpoint(scope, receive, send):
        await receive()
        await send(
            {
                "type": "http.response.start",
                "status": 201,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": b'{"ok": true}'})

    seen = []

    async def client_receives(message):
        if message["type"] == "http.response.body":
            async with CoreSessionFactory() as session:
                seen.append((await session.get(IdempotencyKey, (user_id, "k-1"))).status_code)

    async def request_body():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    middleware = IdempotencyMiddleware(endpoint, api_prefix="/api/v1", resolve_user=lambda _header: user_id)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/anything",
        "query_string": b"",
        "headers": [(b"idempotency-key", b"k-1")],
    }
    await middleware(scope, request_body, client_receives)
    assert seen == [201]


async def test_lifespan_runs_through_middleware(monkeypatch: pytest.MonkeyPatch):
    """Найдено в docker compose: middleware разбирал заголовки у события lifespan, где их нет, —
    uvicorn писал «lifespan unsupported», и не выполнялись проверка схемы и закрытие пулов."""
    calls = []

    async def schema_problem(_engine, section):
        calls.append(("check", section))

    class Engine:
        async def dispose(self):
            calls.append(("dispose",))

    monkeypatch.setattr(main, "schema_problem", schema_problem)
    monkeypatch.setattr(main, "ENGINES", {"core": Engine()})
    events, sent = [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}], []

    async def receive():
        return events.pop(0)

    async def send(message):
        sent.append(message["type"])

    await main.create_app()({"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}}, receive, send)
    assert sent == ["lifespan.startup.complete", "lifespan.shutdown.complete"]
    assert calls == [("check", "core"), ("dispose",)]


# --- Что дальше ------------------------------------------------------------------------------------


async def test_next_steps_show_remaining_path(owner: AsyncClient):
    url = f"/api/v1/companies/{await company_id(owner, 'ООО «Северный Хлеб»')}/applications"
    draft = (await owner.post(url, json=S1)).json()
    steps = draft["next_steps"]
    assert [step["code"] for step in steps] == ["send", "review", "offer", "documents", "sign", "disburse"]
    assert steps[0]["current"] and steps[0]["deadline"] == draft["expires_at"]
    assert steps[0]["waiting_for"] == "client" and not steps[1]["current"]
    assert "раб. дн." in steps[1]["expected"]

    body = (await owner.post(f"/api/v1/applications/{draft['id']}/submit")).json()
    steps = body["next_steps"]
    assert [step["code"] for step in steps] == ["offer", "documents", "sign", "disburse"]
    assert (
        steps[0]["expected"] == "Предложение действует 10 дн." and steps[0]["deadline"] == body["expires_at"]
    )


async def test_root_leads_to_swagger_without_frontend(client: AsyncClient):
    resp = await client.get("/")
    assert resp.status_code == 307 and resp.headers["location"] == "/docs"


def test_json_log_drops_ansi_color_message():
    record = logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, "Started server process", (), None)
    record.color_message = "Started server process [[36m%d[0m]"
    assert "color_message" not in json.loads(JsonFormatter().format(record))
