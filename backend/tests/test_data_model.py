"""Модель данных конвейера: база сама отбрасывает неверные строки, аудит не меняется,
два менеджера не перезапишут решение друг друга (оптимистическая блокировка)."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.core.database import CoreSessionFactory, core_engine
from app.modules.applications.domain.constants import ApplicationStatus
from app.modules.applications.infrastructure.models import Application

INSERT_APPLICATION = text(
    "INSERT INTO applications (id, number, company_id, status, amount, term_months, purpose) "
    "VALUES (:id, :number, :company_id, :status, :amount, :term_months, :purpose)"
)
INSERT_JOB = text("INSERT INTO processing_jobs (application_id, status) VALUES (:application_id, :status)")
INSERT_DECISION = text(
    "INSERT INTO credit_decisions (id, application_id, origin, outcome, offer_amount, offer_term_months, "
    "offer_rate, reasons) VALUES (:id, :application_id, 'auto', :outcome, :amount, :term, :rate, '[]')"
)
INSERT_AUDIT = text(
    "INSERT INTO audit_log (actor, action, entity_type, entity_id, prev_hash, hash) "
    "VALUES ('system', 'test.append_only', 'test', :entity_id, :prev_hash, :hash)"
)


def application_row(company_id: str, **overrides) -> dict:
    row = {
        "id": uuid.uuid4().hex,
        "number": f"T-{uuid.uuid4().hex[:12]}",
        "company_id": uuid.UUID(company_id).hex,
        "status": "draft",
        "amount": 3_000_000,
        "term_months": 24,
        "purpose": "working_capital",
    }
    return row | overrides


async def test_valid_application_is_accepted(companies: dict):
    company_id = companies["ООО «СтройДом»"]["id"]
    async with core_engine.connect() as connection:
        transaction = await connection.begin()
        row = application_row(company_id)
        await connection.execute(INSERT_APPLICATION, row)
        await connection.execute(INSERT_JOB, {"application_id": row["id"], "status": "pending"})
        await connection.execute(INSERT_JOB, {"application_id": row["id"], "status": "done"})
        decision = {"id": uuid.uuid4().hex, "application_id": row["id"], "outcome": "approved"}
        await connection.execute(INSERT_DECISION, decision | {"amount": 3_000_000, "term": 24, "rate": 21.5})
        await transaction.rollback()


@pytest.mark.parametrize(
    "broken",
    [
        {"status": "approved"},  # такого статуса нет — только из машины состояний
        {"amount": 0},
        {"term_months": 400},
        {"purpose": "casino"},
        {"company_id": uuid.uuid4().hex},  # нет такой компании
    ],
)
async def test_broken_application_is_rejected(companies: dict, broken: dict):
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            await connection.execute(
                INSERT_APPLICATION, application_row(companies["Магазин «Уют»"]["id"]) | broken
            )


async def test_application_has_one_active_job(companies: dict):
    """Шаг конвейера не выполнится дважды: у заявки только одна незавершённая задача."""
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            row = application_row(companies["Магазин «Уют»"]["id"])
            await connection.execute(INSERT_APPLICATION, row)
            await connection.execute(INSERT_JOB, {"application_id": row["id"], "status": "pending"})
            await connection.execute(INSERT_JOB, {"application_id": row["id"], "status": "running"})


async def test_offer_needs_its_terms(companies: dict):
    with pytest.raises(IntegrityError):
        async with core_engine.begin() as connection:
            row = application_row(companies["Магазин «Уют»"]["id"])
            await connection.execute(INSERT_APPLICATION, row)
            decision = {
                "id": uuid.uuid4().hex,
                "application_id": row["id"],
                "outcome": "approved_with_changes",
            }
            await connection.execute(INSERT_DECISION, decision | {"amount": None, "term": None, "rate": None})


async def test_audit_log_is_append_only():
    entity_id = uuid.uuid4().hex
    async with core_engine.begin() as connection:
        await connection.execute(
            INSERT_AUDIT, {"entity_id": entity_id, "prev_hash": "0" * 64, "hash": entity_id * 2}
        )
    for statement in (
        "UPDATE audit_log SET reason = 'подмена' WHERE entity_id = :entity_id",
        "DELETE FROM audit_log WHERE entity_id = :entity_id",
    ):
        with pytest.raises(DBAPIError, match="только дополняется"):
            async with core_engine.begin() as connection:
                await connection.execute(text(statement), {"entity_id": entity_id})
    async with core_engine.connect() as connection:
        query = text("SELECT count(*) FROM audit_log WHERE entity_id = :entity_id AND reason IS NULL")
        assert await connection.scalar(query, {"entity_id": entity_id}) == 1


async def test_two_managers_cannot_overwrite_each_other(companies: dict):
    """Оптимистическая блокировка: второй, кто сохранит заявку по устаревшей версии, получит
    конфликт — его решение не затрёт уже принятое."""
    row = application_row(companies["ООО «СтройДом»"]["id"], status="manual_review")
    async with core_engine.begin() as connection:
        await connection.execute(INSERT_APPLICATION, row)

    application_id = uuid.UUID(row["id"])
    async with CoreSessionFactory() as first, CoreSessionFactory() as second:
        mine = await first.get(Application, application_id)
        theirs = await second.get(Application, application_id)
        assert mine.version == theirs.version == 1

        mine.status = ApplicationStatus.PRE_APPROVED
        await first.commit()
        assert mine.version == 2

        theirs.status = ApplicationStatus.REJECTED
        with pytest.raises(StaleDataError):
            await second.commit()

    async with CoreSessionFactory() as session:
        saved = await session.get(Application, application_id)
        assert (saved.status, saved.version) == (ApplicationStatus.PRE_APPROVED, 2)


async def test_company_with_applications_cannot_be_deleted(auth_client: AsyncClient):
    company = (
        await auth_client.post(
            "/api/v1/companies", json={"legal_form": "ooo", "name": "С заявкой", "activity": "Торговля"}
        )
    ).json()
    async with core_engine.begin() as connection:
        await connection.execute(INSERT_APPLICATION, application_row(company["id"]))

    resp = await auth_client.delete(f"/api/v1/companies/{company['id']}")
    assert (resp.status_code, resp.json()["code"]) == (409, "company_has_applications")
    assert (await auth_client.get(f"/api/v1/companies/{company['id']}")).status_code == 200
