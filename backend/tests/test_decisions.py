"""Шесть сценариев кейса через API — от отправки до решения — и рабочее место менеджера.

S1 предодобрение · S2 встречное предложение и просьба о пересмотре · S3 уточнения (подробно —
test_applications.py) · S4 ручная проверка: взять, решить, двое менеджеров · S5 отказ с причинами
и подсказками · S6 источник недоступен: повторы, воркер, менеджер."""

import asyncio
import hashlib
import os
import subprocess
import sys
import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.cli.worker import work
from app.core.database import CoreSessionFactory, utcnow
from app.core.rules import rules_settings
from app.modules.applications.application import pipeline
from app.modules.applications.domain.constants import JobStatus
from app.modules.applications.infrastructure.config import applications_settings
from app.modules.applications.infrastructure.models import ProcessingJob
from app.modules.decisions.infrastructure.models import CreditDecision
from app.modules.scoring.infrastructure.models import ScoringResult
from synthetic.specs import SCENARIO_SPECS, TEST_DOMAIN
from tests.conftest import login
from tests.test_applications import company_id

PASSWORD = os.environ["DEMO_USER_PASSWORD"]
SPECS = {spec.scenario.number: spec for spec in SCENARIO_SPECS}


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
async def manager2(client: AsyncClient):
    async with await as_user(client, "manager2") as c:
        yield c


@pytest.fixture
async def analyst(client: AsyncClient):
    async with await as_user(client, "analyst") as c:
        yield c


async def submit_scenario(owner: AsyncClient, number: int, **changes) -> dict:
    """Заявка компании сценария на условиях сценария (docs/TEST_DATA.md) — сразу отправленная."""
    spec = SPECS[number]
    request = spec.scenario.request
    data = {
        "product_slug": request.product_slug,
        "amount": request.amount,
        "term_months": request.term_months,
        "purpose": request.purpose,
        "has_collateral": request.has_collateral,
    } | changes
    resp = await owner.post(f"/api/v1/companies/{await company_id(owner, spec.name)}/applications", json=data)
    assert resp.status_code == 201, resp.json()
    resp = await owner.post(f"/api/v1/applications/{resp.json()['id']}/submit")
    assert resp.status_code == 200, resp.json()
    return resp.json()


def actions(body: dict) -> list[str]:
    return [event["action"] for event in body["history"]]


async def stored(application_id: str, model):
    async with CoreSessionFactory() as session:
        query = select(model).where(model.application_id == uuid.UUID(application_id))
        return list(await session.scalars(query))


def sha256(name: str) -> str:
    return hashlib.sha256((rules_settings.RULES_DIR / f"{name}.toml").read_bytes()).hexdigest()


# --- S1: мгновенное предодобрение ----------------------------------------------------------------


async def test_s1_pre_approved_on_requested_terms(owner: AsyncClient):
    body = await submit_scenario(owner, 1)
    assert body["status"]["code"] == "pre_approved"
    decision = body["decision"]
    assert (decision["outcome"], decision["origin"]) == ("approved", "auto")
    offer = decision["offer"]
    assert (offer["amount"], offer["term_months"], offer["changes"]) == (5_000_000, 24, [])
    assert offer["monthly_payment"] > 0 and offer["valid_until"] == body["expires_at"]
    assert any(reason["code"] == "affordable" for reason in decision["reasons"])
    risk = decision["risk"]
    assert (risk["grade"], risk["is_partial"]) == ("A", False)
    points = [abs(factor["points"]) for factor in risk["factors"]]
    assert points == sorted(points, reverse=True), "самые весомые факторы — первыми"
    assert {"accept_offer", "cancel"} <= set(body["actions"])

    # Оценка и решение воспроизводимы: в БД — версия и хеш правил
    (score,) = await stored(body["id"], ScoringResult)
    (row,) = await stored(body["id"], CreditDecision)
    assert (score.ruleset_version, score.ruleset_hash) == ("scoring-v1", sha256("scoring-v1"))
    assert (row.policy_version, row.policy_hash) == ("credit-policy-v1", sha256("credit-policy-v1"))
    assert row.scoring_result_id == score.id


# --- S2: встречное предложение, просьба о пересмотре ---------------------------------------------


async def test_s2_counter_offer_and_client_escalation(owner: AsyncClient, manager: AsyncClient):
    body = await submit_scenario(owner, 2)
    assert body["status"]["code"] == "pre_approved_with_changes"
    offer = body["decision"]["offer"]
    assert offer["amount"] < 9_000_000 and offer["changes"][0].startswith("Сумма:")
    assert body["decision"]["reasons"][0]["code"] == "amount_reduced"
    assert {"accept_offer", "escalate"} <= set(body["actions"])

    url = f"/api/v1/applications/{body['id']}"
    resp = await owner.post(f"{url}/escalate", json={"comment": "Нужна вся сумма: оборудование стоит 9 млн"})
    body = resp.json()
    assert body["status"]["code"] == "manual_review" and body["decision"] is None
    assert "escalate" not in body["actions"]
    resp = await owner.post(f"{url}/escalate", json={})
    assert (resp.status_code, resp.json()["code"]) == (409, "invalid_transition")

    queue = (await manager.get("/api/v1/bank/applications", params={"assignee": "none"})).json()
    item = next(item for item in queue if item["id"] == body["id"])
    assert item["review_reason"] == "Нужна вся сумма: оборудование стоит 9 млн"
    detail = (await manager.get(f"/api/v1/bank/applications/{body['id']}")).json()
    assert detail["proposal"]["amount"] == offer["amount"], "менеджер видит оспоренное предложение"


# --- S4: ручная проверка менеджером --------------------------------------------------------------


async def test_s4_manager_decides_with_comment(
    owner: AsyncClient, manager: AsyncClient, manager2: AsyncClient, analyst: AsyncClient
):
    body = await submit_scenario(owner, 4)
    assert body["status"]["code"] == "manual_review" and body["decision"] is None
    assert actions(body)[-1] == "escalate"
    bank_url = f"/api/v1/bank/applications/{body['id']}"

    # Раздел банка: клиенту — нет, аналитику — только смотреть
    resp = await owner.get("/api/v1/bank/applications")
    assert (resp.status_code, resp.json()["code"]) == (403, "bank_staff_only")
    assert body["id"] in [item["id"] for item in (await analyst.get("/api/v1/bank/applications")).json()]
    resp = await analyst.post(f"{bank_url}/take")
    assert (resp.status_code, resp.json()["code"]) == (403, "manager_only")
    assert (await analyst.get(bank_url)).json()["actions"] == []

    detail = (await manager.get(bank_url)).json()
    assert detail["actions"] == ["take"] and detail["assignee"] is None
    assert detail["risk"]["grade"] == "D" and detail["proposal"] is not None
    assert {source["source"]: source["status"] for source in detail["sources"]} == {
        "registry": "ok",
        "transparent_business": "ok",
        "credit_bureau": "ok",
    }
    assert {r["code"] for r in detail["decisions"][0]["reasons"]} == {"manual_grade", "manual_discrepancy"}
    assert detail["decisions"][0]["policy_version"] == "credit-policy-v1"
    assert "Пограничная" in detail["review_reason"]

    decision = {
        "outcome": "approve_with_changes",
        "comment": "Одобряем меньшую сумму: долг в БКИ выше заявленного",
    }
    resp = await manager.post(f"{bank_url}/decision", json=decision)
    assert (resp.status_code, resp.json()["code"]) == (409, "not_assignee"), "сначала — взять в работу"

    resp = await manager.post(f"{bank_url}/take", headers={"If-Match": f'"{detail["version"]}"'})
    assert resp.status_code == 200
    taken = resp.json()
    assert taken["assignee"]["full_name"] == "Козлова Мария Игоревна"
    assert set(taken["actions"]) == {"approve", "approve_with_changes", "reject", "request_info"}
    resp = await manager2.post(f"{bank_url}/take")
    assert (resp.status_code, resp.json()["code"]) == (409, "already_assigned")
    assert "Козлова" in resp.json()["detail"]
    resp = await manager2.post(f"{bank_url}/decision", json=decision | {"offer": {"amount": 4_000_000}})
    assert (resp.status_code, resp.json()["code"]) == (409, "not_assignee")

    resp = await manager.post(f"{bank_url}/decision", json=decision | {"offer": {"amount": 6_000_000}})
    assert (resp.status_code, resp.json()["code"]) == (422, "invalid_decision")
    assert resp.json()["issues"][0]["code"] == "offer_unchanged"
    resp = await manager.post(f"{bank_url}/decision", json=decision | {"offer": {"amount": 1}})
    assert resp.json()["issues"][0]["code"] == "amount_out_of_range"
    resp = await manager.post(f"{bank_url}/decision", json=decision | {"comment": "коротко"})
    assert resp.status_code == 422

    resp = await manager.post(
        f"{bank_url}/decision",
        json=decision | {"offer": {"amount": 4_000_000}},
        headers={"If-Match": f'"{taken["version"]}"'},
    )
    assert resp.status_code == 200, resp.json()
    assert resp.json()["status"]["code"] == "pre_approved_with_changes" and resp.json()["actions"] == []
    assert resp.json()["decisions"][0]["decided_by"]["full_name"] == "Козлова Мария Игоревна"

    body = (await owner.get(f"/api/v1/applications/{body['id']}")).json()
    client_decision = body["decision"]
    assert (client_decision["origin"], client_decision["comment"]) == ("manual", decision["comment"])
    assert client_decision["offer"]["amount"] == 4_000_000
    assert client_decision["offer"]["changes"] == ["Сумма: 4 000 000 ₽ вместо 6 000 000 ₽"]
    assert client_decision["hints"], "подсказки — из автоматической оценки"
    assert body["history"][-1]["actor_title"] == "Менеджер банка"
    assert "escalate" in body["actions"], "клиент может попросить пересмотра и ручного решения"


async def test_two_managers_cannot_take_one_application(
    owner: AsyncClient, manager: AsyncClient, manager2: AsyncClient
):
    body = await submit_scenario(owner, 4)
    bank_url = f"/api/v1/bank/applications/{body['id']}"
    version = (await manager.get(bank_url)).headers["ETag"]
    assert version == (await manager2.get(bank_url)).headers["ETag"]

    assert (await manager.post(f"{bank_url}/take", headers={"If-Match": version})).status_code == 200
    resp = await manager2.post(f"{bank_url}/take", headers={"If-Match": version})
    assert (resp.status_code, resp.json()["code"]) == (412, "version_mismatch")
    assert (await manager.post(f"{bank_url}/take")).status_code == 200, "своя заявка — повторно можно"


async def test_manager_requests_document(owner: AsyncClient, manager: AsyncClient):
    body = await submit_scenario(owner, 4)
    bank_url = f"/api/v1/bank/applications/{body['id']}"
    await manager.post(f"{bank_url}/take")
    request = {"outcome": "request_info", "comment": "Нужна выписка, чтобы проверить обороты по счёту"}
    items = [{"document": "bank_statement", "message": "Выписка по счёту за 6 месяцев"}]
    resp = await manager.post(f"{bank_url}/decision", json=request | {"items": items})
    assert resp.json()["status"]["code"] == "needs_info"

    url = f"/api/v1/applications/{body['id']}"
    body = (await owner.get(url)).json()
    assert body["info_request"]["comment"] == request["comment"]
    assert [item["code"] for item in body["info_request"]["items"]] == ["bank_statement"]
    resp = await owner.post(f"{url}/resubmit")
    assert (resp.status_code, resp.json()["code"]) == (422, "info_still_missing")

    files = {"file": ("statement.csv", b"date;amount\n2026-09-01;100000\n", "text/csv")}
    await owner.post(f"{url}/documents", data={"kind": "bank_statement"}, files=files)
    body = (await owner.post(f"{url}/resubmit")).json()
    assert body["status"]["code"] == "manual_review", "дополненная заявка снова у менеджера"
    detail = (await manager.get(bank_url)).json()
    assert detail["assignee"]["full_name"] == "Козлова Мария Игоревна", "у того же менеджера"
    assert [d["origin"] for d in detail["decisions"]][:3] == ["auto", "manual", "auto"]


# --- S5: отказ с причинами и подсказками ---------------------------------------------------------


async def test_s5_rejected_with_reasons_and_hints(owner: AsyncClient):
    body = await submit_scenario(owner, 5)
    assert body["status"]["code"] == "rejected" and body["actions"] == []
    decision = body["decision"]
    assert decision["outcome"] == "rejected" and decision["offer"] is None
    assert {reason["code"] for reason in decision["reasons"]} == {"current_overdue", "tax_arrears"}
    assert "120 дн." in decision["reasons"][0]["text"]
    assert 1 <= len(decision["hints"]) <= 4, "самые весомые подсказки, не все подряд"
    assert decision["risk"]["grade"] == "E"


# --- S6: источник недоступен ---------------------------------------------------------------------


async def test_s6_unavailable_source_retries_then_manager(owner: AsyncClient, manager: AsyncClient):
    body = await submit_scenario(owner, 6)
    assert body["status"]["code"] == "waiting_external", "заявка не потерялась и не упала"
    assert actions(body)[-1] == "wait_for_sources"
    assert "Бюро кредитных историй" in body["history"][-1]["comment"]
    (job,) = await stored(body["id"], ProcessingJob)
    assert job.status == JobStatus.PENDING and job.attempts == 1

    for _ in range(len(applications_settings.ENRICHMENT_RETRY_DELAYS_SECONDS)):
        await pipeline.run_due(now=utcnow() + timedelta(hours=1))  # пауза прошла — повтор
    body = (await owner.get(f"/api/v1/applications/{body['id']}")).json()
    assert body["status"]["code"] == "manual_review"
    assert actions(body).count("wait_for_sources") == 4 and actions(body)[-1] == "escalate"
    (job,) = await stored(body["id"], ProcessingJob)
    assert job.status == JobStatus.DONE

    detail = (await manager.get(f"/api/v1/bank/applications/{body['id']}")).json()
    sources = {source["source"]: source for source in detail["sources"]}
    assert sources["credit_bureau"]["status"] == "unavailable" and sources["registry"]["status"] == "ok"
    assert detail["risk"]["is_partial"] is True, "менеджеру — предварительная оценка без БКИ"
    assert "Бюро кредитных историй" in detail["review_reason"]


async def test_worker_runs_retries(owner: AsyncClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(applications_settings, "ENRICHMENT_RETRY_DELAYS_SECONDS", [0, 0])
    body = await submit_scenario(owner, 6)
    assert body["status"]["code"] == "waiting_external"

    stop = asyncio.Event()
    worker = asyncio.create_task(work(stop, poll_seconds=0.01))
    url = f"/api/v1/applications/{body['id']}"
    for _ in range(200):
        if (status := (await owner.get(url)).json()["status"]["code"]) == "manual_review":
            break
        await asyncio.sleep(0.02)
    stop.set()
    await asyncio.wait_for(worker, timeout=5)
    assert status == "manual_review", "воркер выполнил повторы и передал заявку менеджеру"


async def test_worker_process_runs_retry(owner: AsyncClient):
    """Настоящий процесс воркера: в нём нет роутеров API, которые подгружают модели всех модулей.
    Без них запись в заявку падала на внешнем ключе к users — нашли при проверке в docker compose."""
    body = await submit_scenario(owner, 6)
    async with CoreSessionFactory() as session:
        job = await session.scalar(
            select(ProcessingJob).where(ProcessingJob.application_id == uuid.UUID(body["id"]))
        )
        job.run_after = utcnow() - timedelta(seconds=1)  # пауза прошла
        await session.commit()

    # Моков в отдельном процессе нет — источники не ответят, и воркер снова поставит паузу
    env = os.environ | {"EXTERNAL_SOURCES_URL": "http://127.0.0.1:9", "EXTERNAL_RETRIES": "0"}
    command = [sys.executable, "-m", "app.cli.worker", "--once"]
    result = await asyncio.to_thread(
        subprocess.run, command, env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert "не выполнен" not in result.stderr, result.stderr
    history = actions((await owner.get(f"/api/v1/applications/{body['id']}")).json())
    assert history[-3:] == ["wait_for_sources", "retry_enrichment", "wait_for_sources"]


# --- Правила ---------------------------------------------------------------------------------------


async def test_bank_sees_active_rules(analyst: AsyncClient, owner: AsyncClient):
    rules = {item["kind"]: item for item in (await analyst.get("/api/v1/bank/rules")).json()}
    assert rules["scoring"]["version"] == "scoring-v1"
    assert rules["credit_policy"]["sha256"] == sha256("credit-policy-v1")
    assert "[stop_factors]" in rules["credit_policy"]["content"]
    assert (await owner.get("/api/v1/bank/rules")).status_code == 403
