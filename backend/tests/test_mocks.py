"""Мок-сервисы внешних источников: контракты ответов, ошибки, инъекция сбоев, управление."""

import logging
import time
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from mocks.config import MockConfig
from mocks.main import create_app, mask_inn
from synthetic.generator import generate_world
from synthetic.model import Group

WORLD = generate_world()
BY_KEY = {company.key: company for company in WORLD.companies}
STRONG = BY_KEY["s1-severny-khleb"]
IP_STOPPED = BY_KEY["s5-ip-sokolova"]
BUREAU_DOWN = BY_KEY["s6-gorizont-stroy"]
PROSPECTS = [company for company in WORLD.companies if company.group == Group.PROSPECT]
CONSENT = {"given": True, "given_at": "2026-10-20T10:00:00Z", "purpose": "credit_application"}


def mocks(**overrides) -> AsyncClient:
    config = MockConfig(LATENCY_MS=0, JITTER_MS=0, TIMEOUT_DELAY_MS=50, FAULT_SEED=1, **overrides)
    return AsyncClient(transport=ASGITransport(app=create_app(WORLD, config)), base_url="http://mocks")


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with mocks() as c:
        yield c


async def report(client: AsyncClient, inn: str, consent: dict = CONSENT):
    return await client.post("/credit-bureau/v1/reports", json={"inn": inn, "consent": consent})


async def test_registry_record(client: AsyncClient):
    resp = await client.get(f"/registry/v1/companies/{STRONG.inn}")
    assert resp.status_code == 200
    body = resp.json()
    assert (body["inn"], body["ogrn"], body["kind"]) == (STRONG.inn, STRONG.ogrn, "legal_entity")
    assert body["status"] == {"code": "active", "title": "Действующее"}
    assert body["okved"]["code"] == "10.71" and body["okved"]["title"].startswith("Производство хлеба")
    assert body["founders"] == [{"full_name": "Соколова Анна Викторовна", "share_percent": 100}]
    assert body["registration_date"] == "2019-04-11"

    ip = (await client.get(f"/registry/v1/companies/{IP_STOPPED.inn}")).json()
    assert (ip["kind"], ip["founders"], ip["authorized_capital"]) == ("individual_entrepreneur", [], None)
    assert ip["head"] == {
        "full_name": "Соколова Анна Викторовна",
        "position": "Индивидуальный предприниматель",
    }


async def test_tax_profile(client: AsyncClient):
    body = (await client.get(f"/transparent-business/v1/companies/{IP_STOPPED.inn}")).json()
    assert body["tax_arrears"] == 310_000
    assert body["year"] == 2025 and body["revenue"] == IP_STOPPED.tax.revenue
    assert set(body["flags"]) == {"mass_address", "mass_head", "unreliable_info"}


async def test_credit_report(client: AsyncClient):
    body = (await report(client, IP_STOPPED.inn)).json()
    assert body["summary"]["current_overdue_days"] == 120
    assert body["summary"]["current_overdue_amount"] == 450_000
    assert body["summary"]["total_outstanding"] == 950_000
    assert {loan["status"] for loan in body["loans"]} <= {"active", "closed"}


async def test_bureau_requires_consent(client: AsyncClient):
    resp = await report(client, STRONG.inn, CONSENT | {"given": False})
    assert (resp.status_code, resp.json()["code"]) == (422, "consent_required")


async def test_unknown_and_invalid_inn(client: AsyncClient):
    resp = await client.get("/registry/v1/companies/1234567890")
    assert (resp.status_code, resp.json()["code"]) == (404, "not_found")
    resp = await client.get("/registry/v1/companies/12345")
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_error")
    assert (await report(client, "1234567890")).status_code == 404


async def test_error_rate_and_reset(client: AsyncClient):
    url = f"/registry/v1/companies/{STRONG.inn}"
    await client.put("/_control/faults/registry", json={"error_rate": 1})
    resp = await client.get(url)
    assert (resp.status_code, resp.json()["code"], resp.headers["Retry-After"]) == (
        503,
        "source_unavailable",
        "1",
    )
    assert (await client.get(f"/transparent-business/v1/companies/{STRONG.inn}")).status_code == 200

    await client.post("/_control/reset")
    assert (await client.get(url)).status_code == 200


async def test_env_error_rate():
    async with mocks(ERROR_RATE=1.0) as c:
        assert (await c.get(f"/registry/v1/companies/{STRONG.inn}")).status_code == 503


async def test_company_specific_behaviors(client: AsyncClient):
    assert (await report(client, BUREAU_DOWN.inn)).status_code == 503  # сценарий 6
    assert (await client.get(f"/registry/v1/companies/{BUREAU_DOWN.inn}")).status_code == 200

    broken = next(c for c in PROSPECTS if c.behaviors.get("transparent_business"))
    resp = await client.get(f"/transparent-business/v1/companies/{broken.inn}")
    assert resp.status_code == 200 and "tax_regime" not in resp.json(), "ответ не по контракту"

    slow = next(c for c in PROSPECTS if c.behaviors.get("registry"))
    started = time.monotonic()
    assert (await client.get(f"/registry/v1/companies/{slow.inn}")).status_code == 200
    assert time.monotonic() - started >= 0.05, "ответ задержан на TIMEOUT_DELAY_MS"

    liquidating = next(c for c in PROSPECTS if c.registry.status == "liquidating")
    body = (await client.get(f"/registry/v1/companies/{liquidating.inn}")).json()
    assert body["status"]["code"] == "liquidating"


async def test_behavior_per_inn_can_be_changed(client: AsyncClient):
    url = f"/registry/v1/companies/{STRONG.inn}"
    change = {"source": "registry", "behavior": "unavailable"}
    snapshot = (await client.put(f"/_control/inns/{STRONG.inn}", json=change)).json()
    assert snapshot["inn_behaviors"][STRONG.inn] == {"registry": "unavailable"}
    assert (await client.get(url)).status_code == 503

    await client.put(f"/_control/inns/{STRONG.inn}", json={"source": "registry", "behavior": None})
    assert (await client.get(url)).status_code == 200
    resp = await client.put(
        f"/_control/inns/{STRONG.inn}", json={"source": "registry", "behavior": "explode"}
    )
    assert resp.status_code == 422


async def test_control_token():
    async with mocks(CONTROL_TOKEN="secret") as c:
        resp = await c.put("/_control/faults/registry", json={"error_rate": 1})
        assert (resp.status_code, resp.json()["code"]) == (403, "forbidden")
        resp = await c.put(
            "/_control/faults/registry", json={"error_rate": 1}, headers={"X-Control-Token": "secret"}
        )
        assert resp.json()["sources"]["registry"]["error_rate"] == 1


async def test_service_endpoints(client: AsyncClient):
    assert (await client.get("/health")).json() == {"status": "ok", "seed": WORLD.seed, "companies": 39}
    assert len((await client.get("/_control/companies")).json()) == 39
    resp = await client.get(f"/registry/v1/companies/{STRONG.inn}", headers={"X-Request-Id": "req-42"})
    assert resp.headers["X-Request-Id"] == "req-42"


async def test_log_does_not_contain_inn_of_entrepreneur(client: AsyncClient):
    records: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: records.append(record.getMessage())
    logger = logging.getLogger("mocks")
    logger.addHandler(handler)
    try:
        await client.get(f"/registry/v1/companies/{IP_STOPPED.inn}")
        await report(client, IP_STOPPED.inn)
    finally:
        logger.removeHandler(handler)
    assert len(records) == 2
    assert all(IP_STOPPED.inn not in line and mask_inn(IP_STOPPED.inn) in line for line in records)
    assert mask_inn("000304771044") == "00********44"
