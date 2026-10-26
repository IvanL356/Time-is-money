"""Оформление и выдача (имитация): принять предложение → договор и график → подпись → выдача.
И истечение сроков: черновик, уточнения, предложение, подпись."""

import os
import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.core.database import CoreSessionFactory, utcnow
from app.modules.applications.application import pipeline
from app.modules.applications.infrastructure.models import Application
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_applications import S1, company_id
from tests.test_decisions import actions, submit_scenario

PASSWORD = os.environ["DEMO_USER_PASSWORD"]


@pytest.fixture
async def owner(client: AsyncClient):
    async with await login(client, f"owner@{TEST_DOMAIN}", PASSWORD) as c:
        yield c


@pytest.fixture
async def accountant(client: AsyncClient):
    async with await login(client, f"accountant@{TEST_DOMAIN}", PASSWORD) as c:
        yield c


def bank_documents(body: dict) -> list[dict]:
    return [document for document in body["documents"] if document["origin"] == "bank"]


async def move_deadline(application_id: str, delta: timedelta) -> None:
    """Сдвинуть срок действия клиента — как будто прошло время."""
    async with CoreSessionFactory() as session:
        await session.execute(
            update(Application)
            .where(Application.id == uuid.UUID(application_id))
            .values(expires_at=utcnow() + delta)
        )
        await session.commit()


async def test_from_pre_approval_to_disbursement(owner: AsyncClient, accountant: AsyncClient):
    body = await submit_scenario(owner, 1)
    url = f"/api/v1/applications/{body['id']}"
    resp = await accountant.post(f"{url}/accept")
    assert (resp.status_code, resp.json()["code"]) == (403, "application_permission_denied"), (
        "условия принимает собственник"
    )

    body = (await owner.post(f"{url}/accept", headers={"If-Match": f'"{body["version"]}"'})).json()
    assert body["status"]["code"] == "documents_ready"
    assert actions(body)[-2:] == ["accept_offer", "prepare_documents"]
    assert "sign" in body["actions"] and body["next_steps"][0]["code"] == "sign"
    assert body["expires_at"] is not None and body["next_steps"][0]["deadline"] == body["expires_at"]
    documents = bank_documents(body)
    assert {document["kind"] for document in documents} == {"loan_agreement", "payment_schedule"}

    agreement = next(document for document in documents if document["kind"] == "loan_agreement")
    text = (await owner.get(f"{url}/documents/{agreement['id']}")).content.decode()
    assert "КРЕДИТНЫЙ ДОГОВОР № " + body["number"] in text and "5 000 000 ₽" in text and "18 %" in text
    assert "НЕ ИМЕЕТ ЮРИДИЧЕСКОЙ СИЛЫ" in text
    plan = next(document for document in documents if document["kind"] == "payment_schedule")
    rows = (await owner.get(f"{url}/documents/{plan['id']}")).content.decode().strip().split("\n")
    assert len(rows) == 1 + 24 and rows[-1].endswith(";0"), "24 платежа, последний закрывает долг"

    resp = await owner.post(f"{url}/sign", json={"document_hashes": [agreement["sha256"]]})
    assert (resp.status_code, resp.json()["code"]) == (409, "documents_changed"), "подписывают оба документа"
    hashes = [document["sha256"] for document in documents]
    resp = await accountant.post(f"{url}/sign", json={"document_hashes": hashes})
    assert resp.status_code == 403, "подписывает собственник"

    body = (await owner.post(f"{url}/sign", json={"document_hashes": hashes})).json()
    assert body["status"]["code"] == "disbursed" and body["status"]["is_final"]
    assert actions(body)[-2:] == ["sign", "disburse"]
    assert "5 000 000 ₽ перечислены" in body["history"][-1]["comment"]
    assert all(document["signed_at"] for document in bank_documents(body))
    assert body["next_steps"] == [] and body["actions"] == []
    assert body["decision"]["offer"]["amount"] == 5_000_000, "решение видно и после выдачи"


async def test_counter_offer_terms_go_into_agreement(owner: AsyncClient):
    body = await submit_scenario(owner, 2)
    offer = body["decision"]["offer"]
    body = (await owner.post(f"/api/v1/applications/{body['id']}/accept")).json()
    agreement = next(d for d in bank_documents(body) if d["kind"] == "loan_agreement")
    text = (
        await owner.get(f"/api/v1/applications/{body['id']}/documents/{agreement['id']}")
    ).content.decode()
    amount = f"{offer['amount']:,}".replace(",", " ") + " ₽"
    assert f"на сумму {amount}" in text, "в договоре — условия банка, а не запрошенные"


async def test_expired_offer_cannot_be_accepted(owner: AsyncClient):
    body = await submit_scenario(owner, 1)
    await move_deadline(body["id"], timedelta(seconds=-1))
    resp = await owner.post(f"/api/v1/applications/{body['id']}/accept")
    assert (resp.status_code, resp.json()["code"]) == (409, "offer_expired")

    assert await pipeline.expire_due() >= 1
    body = (await owner.get(f"/api/v1/applications/{body['id']}")).json()
    assert (
        body["status"]["code"] == "expired"
        and body["history"][-1]["comment"] == "Предложение банка не принято в срок"
    )
    assert body["decision"]["outcome"] == "approved", "что предлагали — видно и после истечения"
    feed = (await owner.get("/api/v1/notifications", params={"limit": 200})).json()["items"]
    assert any(n["application_id"] == body["id"] and "истёк срок" in n["title"] for n in feed)


async def test_expiry_closes_only_overdue(owner: AsyncClient):
    url = f"/api/v1/companies/{await company_id(owner, 'ООО «Северный Хлеб»')}/applications"
    fresh = (await owner.post(url, json=S1)).json()
    stale = (await owner.post(url, json=S1)).json()
    await move_deadline(stale["id"], timedelta(days=-1))
    await pipeline.expire_due()
    assert (await owner.get(f"/api/v1/applications/{stale['id']}")).json()["status"]["code"] == "expired"
    assert (await owner.get(f"/api/v1/applications/{fresh['id']}")).json()["status"]["code"] == "draft"

    signing = await submit_scenario(owner, 1)
    body = (await owner.post(f"/api/v1/applications/{signing['id']}/accept")).json()
    await move_deadline(body["id"], timedelta(seconds=-1))
    hashes = [document["sha256"] for document in bank_documents(body)]
    resp = await owner.post(f"/api/v1/applications/{body['id']}/sign", json={"document_hashes": hashes})
    assert (resp.status_code, resp.json()["code"]) == (409, "signature_expired")
