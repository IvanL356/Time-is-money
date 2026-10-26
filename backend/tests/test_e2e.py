"""Сквозные сценарии кейса — от отправки заявки до итога, как их проходит жюри.

Каждый сценарий доводится до конечного статуса: выдача, отказ или закрытие. Отдельные шаги
подробно проверяют test_decisions.py, test_paperwork.py, test_notifications.py, test_audit.py;
здесь — что они складываются в один путь без ручных обходов."""

import os
from datetime import timedelta

import pytest
from httpx import AsyncClient

from app.core.database import utcnow
from app.modules.applications.application import pipeline
from synthetic.config import world_from_settings
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_decisions import actions, submit_scenario

PASSWORD = os.environ["DEMO_USER_PASSWORD"]
TEKHNOSKLAD = next(c for c in world_from_settings().companies if c.key == "s3-tekhnosklad")


@pytest.fixture
async def team(client: AsyncClient):
    users = {
        name: await login(client, f"{name}@{TEST_DOMAIN}", PASSWORD)
        for name in ("owner", "manager", "analyst")
    }
    yield users
    for user in users.values():
        await user.aclose()


async def accept_and_sign(owner: AsyncClient, application_id: str) -> dict:
    url = f"/api/v1/applications/{application_id}"
    body = (await owner.post(f"{url}/accept")).json()
    assert body["status"]["code"] == "documents_ready", body["status"]
    hashes = [document["sha256"] for document in body["documents"] if document["origin"] == "bank"]
    return (await owner.post(f"{url}/sign", json={"document_hashes": hashes})).json()


async def journal_actions(analyst: AsyncClient, application_id: str) -> list[str]:
    records = (
        await analyst.get("/api/v1/bank/audit", params={"entity_id": application_id, "limit": 500})
    ).json()
    return [record["action"] for record in reversed(records)]


async def test_s1_instant_pre_approval_to_disbursement(team):
    owner, analyst = team["owner"], team["analyst"]
    body = await submit_scenario(owner, 1)
    assert body["status"]["code"] == "pre_approved"
    body = await accept_and_sign(owner, body["id"])
    assert body["status"]["code"] == "disbursed"
    assert actions(body)[-4:] == ["accept_offer", "prepare_documents", "sign", "disburse"]
    assert (await journal_actions(analyst, body["id"]))[-1] == "application.disburse"


async def test_s2_counter_offer_reviewed_by_manager_then_signed(team):
    owner, manager = team["owner"], team["manager"]
    body = await submit_scenario(owner, 2)
    assert body["status"]["code"] == "pre_approved_with_changes"
    url = f"/api/v1/applications/{body['id']}"
    await owner.post(f"{url}/escalate", json={"comment": "Нужна сумма больше: закупаем оборудование"})

    bank_url = f"/api/v1/bank/applications/{body['id']}"
    await manager.post(f"{bank_url}/take")
    decision = {
        "outcome": "approve_with_changes",
        "comment": "Готовы на 8 млн при сроке 36 месяцев — платёж по силам бизнесу",
        "offer": {"amount": 8_000_000, "term_months": 36},
    }
    body = (await manager.post(f"{bank_url}/decision", json=decision)).json()
    assert body["status"]["code"] == "pre_approved_with_changes"

    client_view = (await owner.get(url)).json()
    assert (
        client_view["decision"]["origin"] == "manual"
        and client_view["decision"]["offer"]["amount"] == 8_000_000
    )
    assert "escalate" not in client_view["actions"], "пересмотр — один раз"
    explanation = (await owner.get(f"{url}/decision/explanation")).json()
    assert explanation["text"].startswith("Решение принял менеджер банка")
    assert (await accept_and_sign(owner, body["id"]))["status"]["code"] == "disbursed"


async def test_s3_needs_info_answered_then_disbursed(team):
    owner = team["owner"]
    body = await submit_scenario(owner, 3)
    assert body["status"]["code"] == "needs_info"
    url = f"/api/v1/applications/{body['id']}"
    collateral = {
        "collateral": {"type": "Оборудование", "description": "Станки ЧПУ, 4 шт.", "value": 25_000_000}
    }
    await owner.patch(url, json={"details": collateral})
    statement = next(d for d in TEKHNOSKLAD.documents if d.kind == "financial_statement")
    files = {"file": (statement.file_name, statement.content.encode(), "text/plain")}
    await owner.post(f"{url}/documents", data={"kind": "financial_statement"}, files=files)
    body = (await owner.post(f"{url}/resubmit")).json()
    assert body["status"]["code"] == "pre_approved"
    assert (await accept_and_sign(owner, body["id"]))["status"]["code"] == "disbursed"


async def test_s4_manual_review_rejected_with_comment(team):
    owner, manager, analyst = team["owner"], team["manager"], team["analyst"]
    body = await submit_scenario(owner, 4)
    assert body["status"]["code"] == "manual_review"
    bank_url = f"/api/v1/bank/applications/{body['id']}"
    await manager.post(f"{bank_url}/take")
    comment = "Отказ: долг в БКИ на 50 % больше заявленного и просрочка 45 дней в прошлом году"
    body = (await manager.post(f"{bank_url}/decision", json={"outcome": "reject", "comment": comment})).json()
    assert body["status"]["code"] == "rejected"

    client_view = (await owner.get(f"/api/v1/applications/{body['id']}")).json()
    assert client_view["decision"]["comment"] == comment and client_view["decision"]["hints"]
    assert client_view["next_steps"] == [] and client_view["status"]["is_final"]
    assert "decision.manual" in await journal_actions(analyst, body["id"])


async def test_s5_rejected_with_explanation(team):
    owner = team["owner"]
    body = await submit_scenario(owner, 5)
    assert body["status"]["code"] == "rejected"
    text = (await owner.get(f"/api/v1/applications/{body['id']}/decision/explanation")).json()["text"]
    assert "просрочка 120 дн." in text and "налоговая задолженность" in text


async def test_s6_source_outage_then_manager_approves(team):
    owner, manager = team["owner"], team["manager"]
    body = await submit_scenario(owner, 6)
    assert body["status"]["code"] == "waiting_external"
    for _ in range(4):
        await pipeline.run_due(now=utcnow() + timedelta(hours=1))
    body = (await owner.get(f"/api/v1/applications/{body['id']}")).json()
    assert body["status"]["code"] == "manual_review"

    bank_url = f"/api/v1/bank/applications/{body['id']}"
    await manager.post(f"{bank_url}/take")
    decision = {"outcome": "approve", "comment": "Кредитную историю проверили вручную — просрочек нет"}
    body = (await manager.post(f"{bank_url}/decision", json=decision)).json()
    assert body["status"]["code"] == "pre_approved"
    assert (await accept_and_sign(owner, body["id"]))["status"]["code"] == "disbursed"
