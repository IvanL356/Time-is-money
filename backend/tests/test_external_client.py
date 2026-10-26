"""Клиент внешних источников: ответы, повторы, таймауты, ответы не по контракту."""

from datetime import UTC, datetime

import httpx
import pytest

from app.integrations.external.client import ExternalSources
from app.integrations.external.contracts import Source
from app.integrations.external.errors import SourceInvalidResponse, SourceNotFound, SourceUnavailable
from synthetic.config import world_from_settings
from synthetic.model import Group
from tests.conftest import MOCKS, in_process_sources

WORLD = world_from_settings()
STRONG = next(c for c in WORLD.companies if c.key == "s1-severny-khleb")
BUREAU_DOWN = next(c for c in WORLD.companies if c.key == "s6-gorizont-stroy")
PROSPECTS = [c for c in WORLD.companies if c.group == Group.PROSPECT]
SLOW = next(c for c in PROSPECTS if c.behaviors.get("registry"))
BROKEN = next(c for c in PROSPECTS if c.behaviors.get("transparent_business"))


async def test_registry_and_tax_profile():
    sources = in_process_sources()
    record, meta = await sources.registry(STRONG.inn)
    assert (record.short_name, record.legal_form, record.is_active) == ("ООО «Северный Хлеб»", "ooo", True)
    assert meta.attempts == 1
    tax, _ = await sources.tax_profile(STRONG.inn)
    assert tax.revenue == STRONG.tax.revenue
    report, _ = await sources.credit_report(STRONG.inn, datetime.now(UTC))
    assert report.summary.worst_overdue_days == 0


async def test_not_found_is_an_answer_not_a_failure():
    with pytest.raises(SourceNotFound) as error:
        await in_process_sources().registry("1234567890")
    assert error.value.meta.attempts == 1, "сведений нет — повторять бессмысленно"


async def test_unavailable_after_retries():
    with pytest.raises(SourceUnavailable) as error:
        await in_process_sources().credit_report(BUREAU_DOWN.inn, datetime.now(UTC))
    assert (error.value.source, error.value.meta.attempts) == (Source.CREDIT_BUREAU, 2)
    assert error.value.status_code == 503


async def test_timeout_is_enforced_by_client():
    with pytest.raises(SourceUnavailable) as error:
        await in_process_sources().registry(SLOW.inn)  # мок «висит» 0,3 с, таймаут клиента 0,1 с
    assert error.value.meta.attempts == 2
    assert error.value.meta.latency_ms < 300


async def test_invalid_response_is_not_retried():
    with pytest.raises(SourceInvalidResponse) as error:
        await in_process_sources().tax_profile(BROKEN.inn)
    assert error.value.meta.attempts == 1


async def test_retry_succeeds_after_temporary_failure():
    calls = []

    async def flaky(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(503, headers={"Retry-After": "1"}, json={"code": "source_unavailable"})
        return await httpx.ASGITransport(app=MOCKS).handle_async_request(request)

    sources = ExternalSources(
        "http://mocks", timeout=1, retries=2, backoff=0, max_wait=0, transport=httpx.MockTransport(flaky)
    )
    record, meta = await sources.registry(STRONG.inn)
    assert record.inn == STRONG.inn and meta.attempts == 2 and len(calls) == 2
