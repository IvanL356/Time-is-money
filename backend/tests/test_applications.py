"""Заявка через API: черновик → отправка → проверка полноты → уточнения → снова на проверку.
Роли участников, If-Match, документы, отмена, чужая компания, сбой шага конвейера.
Оценка риска и решение по сценариям — tests/test_decisions.py."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import CoreSessionFactory
from app.modules.applications.application import pipeline
from app.modules.applications.domain.constants import ApplicationStatus, JobStatus
from app.modules.applications.infrastructure.models import Application, ProcessingJob
from synthetic.config import world_from_settings
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login

PASSWORD = os.environ["DEMO_USER_PASSWORD"]
WORLD = world_from_settings()
TEKHNOSKLAD = next(c for c in WORLD.companies if c.key == "s3-tekhnosklad")
S1 = {"product_slug": "working-capital", "amount": 5_000_000, "term_months": 24, "purpose": "working_capital"}
S3 = {
    "product_slug": "investment",
    "amount": 15_000_000,
    "term_months": 48,
    "purpose": "equipment",
    "has_collateral": True,
}


async def user(client: AsyncClient, name: str) -> AsyncClient:
    return await login(client, f"{name}@{TEST_DOMAIN}", PASSWORD)


@pytest.fixture
async def owner(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    async with await user(client, "owner") as c:
        yield c


@pytest.fixture
async def accountant(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    async with await user(client, "accountant") as c:
        yield c


@pytest.fixture
async def employee(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    async with await user(client, "employee") as c:
        yield c


async def company_id(client: AsyncClient, name: str) -> str:
    return next(c["id"] for c in (await client.get("/api/v1/companies")).json() if c["name"] == name)


async def draft(client: AsyncClient, company: str, data: dict) -> dict:
    resp = await client.post(f"/api/v1/companies/{await company_id(client, company)}/applications", json=data)
    assert resp.status_code == 201, resp.json()
    return resp.json()


def actions(history: list[dict]) -> list[str]:
    return [event["action"] for event in history]


# --- Сценарий 1: заявка сильной компании проходит проверку полноты --------------------------


async def test_draft_is_prefilled_from_recommendation(owner: AsyncClient):
    resp = await owner.post(
        f"/api/v1/companies/{await company_id(owner, 'ООО «Северный Хлеб»')}/applications", json=S1
    )
    assert resp.status_code == 201
    body = resp.json()
    assert resp.headers["ETag"] == f'"{body["version"]}"'
    assert body["number"].startswith("К-") and body["company_name"] == "ООО «Северный Хлеб»"
    assert body["status"]["code"] == "draft" and body["status"]["next_step"]
    assert body["product"] == {"slug": "working-capital", "name": "Кредит на пополнение оборотных средств"}
    assert body["checklist"] == {"ready": True, "issues": []}
    assert set(body["actions"]) == {"submit", "cancel", "edit", "upload_document"}
    assert 0 < body["estimate"]["monthly_payment_from"] < body["estimate"]["monthly_payment_to"]
    assert [stage["state"] for stage in body["progress"]] == ["current", "todo", "todo", "todo", "todo"]
    assert (
        actions(body["history"]) == ["create"]
        and body["history"][0]["actor_title"] == "Собственник или руководитель"
    )
    assert body["expires_at"] is not None


async def test_strong_company_passes_validation(owner: AsyncClient):
    application = await draft(owner, "ООО «Северный Хлеб»", S1)
    url = f"/api/v1/applications/{application['id']}"
    resp = await owner.post(f"{url}/submit")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"]["code"] == "pre_approved", "конвейер прошёл до решения сразу после отправки"
    assert actions(body["history"]) == [
        "create",
        "submit",
        "start_validation",
        "pass_validation",
        "complete_enrichment",
        "complete_scoring",
        "approve",
    ]
    assert body["history"][-1]["actor_title"] == "Банк (автоматически)"
    assert body["submitted_at"] is not None and body["checklist"] is None

    resp = await owner.patch(url, json={"amount": 1})
    assert (resp.status_code, resp.json()["code"]) == (409, "application_not_editable")
    resp = await owner.post(f"{url}/submit")
    assert (resp.status_code, resp.json()["code"]) == (409, "invalid_transition")

    async with CoreSessionFactory() as session:
        stored = await session.get(Application, uuid.UUID(application["id"]))
        job = await session.scalar(select(ProcessingJob).where(ProcessingJob.application_id == stored.id))
    assert stored.company_snapshot["inn"] == "0003010712", "конвейер работает со снимком профиля"
    assert job.status == JobStatus.DONE


async def test_incomplete_draft_cannot_be_submitted(owner: AsyncClient):
    application = await draft(owner, "ООО «Мотор Сервис»", {})
    url = f"/api/v1/applications/{application['id']}"
    assert application["checklist"]["ready"] is False
    resp = await owner.post(f"{url}/submit")
    assert (resp.status_code, resp.json()["code"]) == (422, "application_incomplete")
    assert [issue["code"] for issue in resp.json()["issues"]] == [
        "product_required",
        "amount_required",
        "term_required",
        "purpose_required",
    ]

    await owner.patch(url, json={"product_slug": "express-loan", "amount": 50_000_000, "term_months": 24})
    resp = await owner.post(f"{url}/submit")
    codes = [issue["code"] for issue in resp.json()["issues"]]
    assert codes == ["purpose_required", "amount_out_of_range"]
    resp = await owner.patch(url, json={"product_slug": "nope"})
    assert (resp.status_code, resp.json()["code"]) == (422, "unknown_product")


# --- Сценарий 3: нужны уточнения → дополнение → снова на проверку ---------------------------


async def test_needs_info_loop(owner: AsyncClient, accountant: AsyncClient):
    application = await draft(owner, "ООО «ТехноСклад»", S3)
    url = f"/api/v1/applications/{application['id']}"
    body = (await owner.post(f"{url}/submit")).json()
    assert body["status"]["code"] == "needs_info"
    assert {item["code"] for item in body["info_request"]["items"]} == {
        "collateral_details",
        "financial_statement",
    }
    assert body["info_request"]["deadline"] is not None
    assert body["checklist"]["ready"] is False
    assert {"resubmit", "edit", "upload_document"} <= set(body["actions"])

    # Ответить на уточнения может и бухгалтер компании
    resp = await accountant.post(f"{url}/resubmit")
    assert (resp.status_code, resp.json()["code"]) == (422, "info_still_missing")

    collateral = {
        "collateral": {"type": "Оборудование", "description": "Станки ЧПУ, 4 шт.", "value": 25_000_000}
    }
    resp = await accountant.patch(url, json={"details": collateral})
    assert resp.status_code == 200
    statement = next(d for d in TEKHNOSKLAD.documents if d.kind == "financial_statement")
    resp = await accountant.post(
        f"{url}/documents",
        data={"kind": "financial_statement"},
        files={"file": (statement.file_name, statement.content.encode(), "text/plain")},
    )
    assert resp.status_code == 201 and resp.json()["kind_title"] == "Бухгалтерская отчётность"

    body = (await accountant.get(url)).json()
    assert body["checklist"] == {"ready": True, "issues": []}
    body = (await accountant.post(f"{url}/resubmit")).json()
    assert body["status"]["code"] == "pre_approved"
    assert actions(body["history"])[3:6] == ["request_info", "resubmit", "pass_validation"]
    assert body["details"]["collateral"]["value"] == 25_000_000


# --- Роли и права ------------------------------------------------------------------------------


async def test_employee_prepares_but_cannot_submit(employee: AsyncClient, owner: AsyncClient):
    application = await draft(employee, "ООО «Мотор Сервис»", {"product_slug": "express-loan"})
    url = f"/api/v1/applications/{application['id']}"
    assert set(application["actions"]) == {"edit", "upload_document"}
    assert (
        await employee.patch(url, json={"amount": 2_000_000, "term_months": 12, "purpose": "equipment"})
    ).status_code == 200

    resp = await employee.post(f"{url}/submit")
    assert (resp.status_code, resp.json()["code"]) == (403, "application_permission_denied")
    assert "полномочием" in resp.json()["detail"]
    assert (await owner.post(f"{url}/submit")).json()["status"]["code"] == "pre_approved"


async def test_accountant_authority_differs_by_company(accountant: AsyncClient):
    bread = await draft(accountant, "ООО «Северный Хлеб»", S1)
    resp = await accountant.post(f"/api/v1/applications/{bread['id']}/submit")
    assert resp.status_code == 403, "в «Северном Хлебе» у бухгалтера нет полномочия на подачу"

    sklad = await draft(
        accountant, "ООО «ТехноСклад»", {**S1, "product_slug": "working-capital", "amount": 3_000_000}
    )
    assert (await accountant.post(f"/api/v1/applications/{sklad['id']}/submit")).status_code == 200


async def test_foreign_user_sees_nothing(owner: AsyncClient, stranger: AsyncClient):
    application = await draft(owner, "ООО «Горизонт Строй»", {})
    url = f"/api/v1/applications/{application['id']}"
    for resp in (
        await stranger.get(url),
        await stranger.patch(url, json={"amount": 1_000_000}),
        await stranger.post(f"{url}/submit"),
        await stranger.get(f"{url}/documents"),
    ):
        assert (resp.status_code, resp.json()["code"]) == (404, "application_not_found")
    resp = await stranger.get(f"/api/v1/companies/{application['company_id']}/applications")
    assert (resp.status_code, resp.json()["code"]) == (404, "company_not_found")


# --- Версии, отмена, документы --------------------------------------------------------------


async def test_if_match_protects_from_lost_update(owner: AsyncClient, employee: AsyncClient):
    application = await draft(owner, "ООО «Горизонт Строй»", {"product_slug": "overdraft"})
    url = f"/api/v1/applications/{application['id']}"
    seen = (await employee.get(url)).headers["ETag"]

    resp = await owner.patch(url, json={"amount": 3_000_000}, headers={"If-Match": seen})
    assert resp.status_code == 200 and resp.headers["ETag"] != seen
    resp = await employee.patch(url, json={"amount": 1_000_000}, headers={"If-Match": seen})
    assert (resp.status_code, resp.json()["code"]) == (412, "version_mismatch")
    assert (await owner.get(url)).json()["amount"] == 3_000_000, "правка коллеги не затёрта"


async def test_cancel(owner: AsyncClient):
    application = await draft(owner, "ООО «Вектор Логистик»", {})
    url = f"/api/v1/applications/{application['id']}"
    body = (await owner.post(f"{url}/cancel", json={"reason": "Нашли деньги"})).json()
    assert body["status"] | {"description": None, "next_step": None} == {
        "code": "cancelled",
        "title": "Отменена",
        "description": None,
        "next_step": None,
        "stage": "finished",
        "stage_title": "Итог",
        "waiting_for": "nobody",
        "is_final": True,
    }
    assert body["actions"] == [] and body["history"][-1]["comment"] == "Нашли деньги"
    assert "skipped" in {stage["state"] for stage in body["progress"]}
    resp = await owner.post(f"{url}/cancel", json={})
    assert (resp.status_code, resp.json()["code"]) == (409, "invalid_transition")


async def test_documents(owner: AsyncClient):
    application = await draft(owner, "ООО «Вектор Логистик»", {})
    url = f"/api/v1/applications/{application['id']}/documents"

    def upload(kind: str = "bank_statement", content: bytes = b"x", content_type: str = "text/plain"):
        return owner.post(url, data={"kind": kind}, files={"file": ("vypiska.txt", content, content_type)})

    document = (await upload(content="Обороты за 3 месяца".encode())).json()
    assert (document["size_bytes"], document["title"]) == (
        len("Обороты за 3 месяца".encode()),
        "Выписка по счёту",
    )
    download = await owner.get(f"{url}/{document['id']}")
    assert download.content == "Обороты за 3 месяца".encode()
    assert "attachment" in download.headers["Content-Disposition"]
    assert [d["id"] for d in (await owner.get(url)).json()] == [document["id"]]

    assert (await upload(content_type="application/x-msdownload")).status_code == 415
    assert (await upload(content=b"")).json()["code"] == "empty_document"
    assert (await upload(content=b"0" * (5 * 1024 * 1024 + 1))).status_code == 413
    assert (await upload(kind="loan_agreement")).json()["code"] == "document_kind_not_allowed"


async def test_list_for_company(owner: AsyncClient):
    application = await draft(owner, "ИП Соколова Анна Викторовна", {"product_slug": "express-loan"})
    listing = (await owner.get(f"/api/v1/companies/{application['company_id']}/applications")).json()
    assert listing[0]["id"] == application["id"]
    assert listing[0]["status"]["title"] == "Черновик"
    assert listing[0]["product"]["slug"] == "express-loan"


# --- Заявка из консультации ------------------------------------------------------------------


async def test_application_from_consultation(demo_client: AsyncClient, companies: dict):
    company = companies["ООО «СтройДом»"]
    consultation = (
        await demo_client.post("/api/v1/consultations", json={"company_id": company["id"]})
    ).json()
    url = f"/api/v1/consultations/{consultation['id']}"
    resp = await demo_client.post(f"{url}/application", json={"product_slug": "working-capital"})
    assert (resp.status_code, resp.json()["code"]) == (409, "loan_params_incomplete")

    await demo_client.post(f"{url}/messages", json={"content": "Нужно 3 млн на закупку товара на 2 года"})
    resp = await demo_client.post(f"{url}/application", json={"product_slug": "working-capital"})
    assert resp.status_code == 201
    body = resp.json()
    assert (body["amount"], body["term_months"], body["purpose"]) == (3_000_000, 24, "working_capital")
    assert body["checklist"]["ready"] is True, "из диалога — сразу готовая к отправке заявка"


# --- Сбой шага конвейера не теряет заявку ------------------------------------------------------


async def test_failed_step_keeps_application_in_queue(owner: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    async def broken(*_args):
        raise RuntimeError("каталог недоступен")

    monkeypatch.setitem(pipeline.STEPS, ApplicationStatus.VALIDATION, broken)
    application = await draft(owner, "ООО «Северный Хлеб»", S1)
    body = (await owner.post(f"/api/v1/applications/{application['id']}/submit")).json()
    assert body["status"]["code"] == "validation", "шаг упал — заявка осталась на своём шаге"

    async with CoreSessionFactory() as session:
        query = select(ProcessingJob).where(ProcessingJob.application_id == uuid.UUID(application["id"]))
        job = await session.scalar(query)
        assert (job.status, job.attempts) == (JobStatus.PENDING, 1)
        assert "каталог недоступен" in job.last_error

    monkeypatch.undo()
    # Так задачу подберёт воркер, когда подойдёт срок повтора (берём именно её: в очереди могут
    # быть задачи других тестов)
    assert await pipeline.claim(job.application_id, now=job.run_after) == job.application_id
    await pipeline.execute(job.application_id)
    assert (await owner.get(f"/api/v1/applications/{application['id']}")).json()["status"][
        "code"
    ] == "pre_approved"
