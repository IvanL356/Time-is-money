"""Журнал аудита: каждое действие с заявкой и компанией — запись с цепочкой хешей.

Сценарии — через API в общей тестовой базе. Подмену и отказ сохранить изменение без записи —
на отдельной базе: в общей журнал защищён триггером, и подменить запись там нельзя."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.modules.audit.application import services as audit
from app.modules.audit.domain.constants import AuditActor
from app.modules.audit.domain.values import AuditEntry
from app.modules.audit.infrastructure.models import AuditRecord
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_decisions import submit_scenario

PASSWORD = os.environ["DEMO_USER_PASSWORD"]


async def as_user(client: AsyncClient, name: str) -> AsyncClient:
    return await login(client, f"{name}@{TEST_DOMAIN}", PASSWORD)


@pytest.fixture
async def owner(client: AsyncClient):
    async with await as_user(client, "owner") as c:
        yield c


@pytest.fixture
async def manager(client: AsyncClient):
    async with await as_user(client, "manager") as c:
        yield c


@pytest.fixture
async def analyst(client: AsyncClient):
    async with await as_user(client, "analyst") as c:
        yield c


async def journal(analyst: AsyncClient, entity_id: str) -> list[dict]:
    """Записи по объекту — от старых к новым."""
    resp = await analyst.get("/api/v1/bank/audit", params={"entity_id": entity_id, "limit": 500})
    assert resp.status_code == 200, resp.json()
    return list(reversed(resp.json()))


# --- Что попадает в журнал --------------------------------------------------------------------------


async def test_pipeline_steps_are_audited(owner: AsyncClient, analyst: AsyncClient):
    body = await submit_scenario(owner, 1)
    records = await journal(analyst, body["id"])
    actions = [record["action"] for record in records]
    assert actions[:2] == ["application.create", "application.submit"]
    assert actions.count("enrichment.fetch") == 3
    tail = [a for a in actions if a not in ("enrichment.fetch",)][-6:]
    assert tail == [
        "application.pass_validation",
        "application.complete_enrichment",
        "scoring.result",
        "application.complete_scoring",
        "decision.auto",
        "application.approve",
    ]
    submit = records[1]
    assert (submit["actor"], submit["actor_role"], submit["data"]["to"]) == ("client", "owner", "submitted")
    decision = next(record for record in records if record["action"] == "decision.auto")
    assert (
        decision["data"]["policy_version"] == "credit-policy-v1"
        and len(decision["data"]["policy_hash"]) == 64
    )
    scoring = next(record for record in records if record["action"] == "scoring.result")
    assert scoring["data"]["ruleset_version"] == "scoring-v1" and scoring["data"]["grade"] == "A"
    # Шаги конвейера выполнены в том же запросе «Отправить» — у них его номер
    assert {record["request_id"] for record in records[1:]} == {submit["request_id"]}
    assert all(record["prev_hash"] != record["hash"] for record in records)


async def test_manager_actions_are_audited(owner: AsyncClient, manager: AsyncClient, analyst: AsyncClient):
    body = await submit_scenario(owner, 4)
    bank_url = f"/api/v1/bank/applications/{body['id']}"
    await manager.post(f"{bank_url}/take")
    comment = "Одобряем меньшую сумму: долг в БКИ выше заявленного"
    await manager.post(
        f"{bank_url}/decision",
        json={"outcome": "approve_with_changes", "comment": comment, "offer": {"amount": 4_000_000}},
    )
    records = await journal(analyst, body["id"])
    assign = next(record for record in records if record["action"] == "application.assign")
    assert (assign["actor"], assign["actor_role"]) == ("bank", "manager")
    manual = next(record for record in records if record["action"] == "decision.manual")
    assert manual["reason"] == comment and manual["data"]["offer"]["amount"] == 4_000_000
    assert records[-1]["action"] == "application.approve_with_changes"


async def test_company_changes_are_audited(auth_client: AsyncClient, analyst: AsyncClient):
    resp = await auth_client.post(
        "/api/v1/companies", json={"legal_form": "ooo", "name": "ООО «Журнал»", "activity": "Торговля"}
    )
    company = resp.json()
    await auth_client.patch(f"/api/v1/companies/{company['id']}", json={"employees_count": 7})
    assert (await auth_client.delete(f"/api/v1/companies/{company['id']}")).status_code == 204
    records = await journal(analyst, company["id"])
    assert [record["action"] for record in records] == ["company.create", "company.update", "company.delete"]
    assert records[1]["data"] == {"changes": {"employees_count": 7}}
    assert records[2]["data"]["name"] == "ООО «Журнал»", "запись переживает удаление компании"


async def test_journal_filters_and_access(analyst: AsyncClient, manager: AsyncClient, owner: AsyncClient):
    page = (await analyst.get("/api/v1/bank/audit", params={"action": "decision.", "limit": 2})).json()
    assert len(page) == 2 and all(record["action"].startswith("decision.") for record in page)
    older = (await analyst.get("/api/v1/bank/audit", params={"before_id": page[-1]["id"], "limit": 1})).json()
    assert older[0]["id"] < page[-1]["id"]
    check = (await analyst.get("/api/v1/bank/audit/verify")).json()
    assert check["checked"] > 0 and set(check) >= {"intact", "broken_at", "last_hash"}
    resp = await manager.get("/api/v1/bank/audit")
    assert (resp.status_code, resp.json()["code"]) == (403, "analyst_only")
    assert (await owner.get("/api/v1/bank/audit")).json()["code"] == "bank_staff_only"


# --- Цепочка и транзакции — на отдельной базе --------------------------------------------------------


@pytest.fixture
async def isolated(tmp_path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Своя SQLite-база только с журналом и без триггера: так можно проверить, что подмену видно."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'audit.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(AuditRecord.__table__.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def entry(number: int) -> AuditEntry:
    return AuditEntry(
        actor=AuditActor.SYSTEM,
        action="application.approve",
        entity_type="application",
        entity_id=f"A-{number}",
        data={"rate": 18.25, "decision_id": uuid.UUID(int=number), "offer": {"amount": 5_000_000}},
    )


async def test_tampering_is_detected(isolated: async_sessionmaker[AsyncSession]):
    async with isolated() as session:
        for number in (1, 2, 3):
            await audit.record(session, entry(number))
        await session.commit()
        check = await audit.verify(session)
        assert (check.intact, check.checked) == (True, 3)

        await session.execute(text("UPDATE audit_log SET reason = 'подмена' WHERE id = 2"))
        await session.commit()
        check = await audit.verify(session)
        assert (check.intact, check.broken_at, check.checked) == (False, 2, 1)


async def test_change_cannot_be_saved_without_its_audit_record(isolated: async_sessionmaker[AsyncSession]):
    async with isolated() as session:
        audit.stage(session, entry(1))
        with pytest.raises(RuntimeError, match="аудита не сохранены"):
            await session.commit()
        await session.rollback()  # откат отбрасывает и запись журнала
        await session.commit()
        assert (await audit.verify(session)).checked == 0

        audit.stage(session, entry(2))
        await audit.write_pending(session)
        await session.commit()
        assert (await audit.verify(session)).checked == 1
