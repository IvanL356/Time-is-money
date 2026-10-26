"""Уведомления в кабинете: участникам компании — о важном по заявке, менеджерам — об очереди."""

import os

import pytest
from httpx import AsyncClient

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
async def accountant(client: AsyncClient):
    async with await as_user(client, "accountant") as c:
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


async def about(user: AsyncClient, application_id: str) -> list[dict]:
    """Уведомления пользователя по заявке — от старых к новым."""
    feed = (await user.get("/api/v1/notifications", params={"limit": 200})).json()
    return [item for item in reversed(feed["items"]) if item["application_id"] == application_id]


async def test_company_members_are_notified(owner: AsyncClient, accountant: AsyncClient):
    body = await submit_scenario(owner, 3)  # «ТехноСклад»: банк просит залог и отчётность
    assert body["status"]["code"] == "needs_info"

    mine = await about(owner, body["id"])
    assert [item["kind"] for item in mine] == ["action_required"], "о своей отправке автору не сообщаем"
    assert mine[0]["title"] == f"Банк просит дополнить заявку {body['number']}"
    assert "дополнительные сведения" in mine[0]["body"] and "отправьте её снова" in mine[0]["body"]

    colleague = await about(accountant, body["id"])
    assert [item["title"] for item in colleague] == [
        f"Заявка {body['number']} отправлена в банк",
        f"Банк просит дополнить заявку {body['number']}",
    ]


async def test_reading_notifications(owner: AsyncClient, stranger: AsyncClient):
    body = await submit_scenario(owner, 5)  # отказ
    (item,) = await about(owner, body["id"])
    assert item["kind"] == "status_changed" and item["read_at"] is None
    assert "просрочка 120 дн." in item["body"], "причина отказа — в тексте уведомления"

    before = (await owner.get("/api/v1/notifications")).json()["unread_count"]
    resp = await stranger.post(f"/api/v1/notifications/{item['id']}/read")
    assert (resp.status_code, resp.json()["code"]) == (404, "notification_not_found"), (
        "чужое — как несуществующее"
    )
    read = (await owner.post(f"/api/v1/notifications/{item['id']}/read")).json()
    assert read["read_at"] is not None
    assert (await owner.get("/api/v1/notifications")).json()["unread_count"] == before - 1
    unread = (await owner.get("/api/v1/notifications", params={"unread_only": True})).json()["items"]
    assert item["id"] not in [n["id"] for n in unread]

    assert (await owner.post("/api/v1/notifications/read-all")).json()["marked"] == before - 1
    assert (await owner.get("/api/v1/notifications")).json()["unread_count"] == 0


async def test_managers_see_review_queue(
    owner: AsyncClient, manager: AsyncClient, manager2: AsyncClient, analyst: AsyncClient
):
    body = await submit_scenario(owner, 4)
    for colleague in (manager, manager2):
        (notice,) = await about(colleague, body["id"])
        assert notice["kind"] == "review_queue" and "Вектор Логистик" in notice["title"]
    assert await about(analyst, body["id"]) == [], "аналитик не разбирает очередь"
    assert [item["title"] for item in await about(owner, body["id"])] == [
        f"Заявку {body['number']} рассматривает менеджер банка"
    ]

    bank_url = f"/api/v1/bank/applications/{body['id']}"
    await manager.post(f"{bank_url}/take")
    items = [{"document": "bank_statement", "message": "Выписка по счёту за 6 месяцев"}]
    await manager.post(
        f"{bank_url}/decision",
        json={"outcome": "request_info", "comment": "Нужна выписка, чтобы проверить обороты", "items": items},
    )
    asked = (await about(owner, body["id"]))[-1]
    assert asked["kind"] == "action_required" and "Нужна выписка" in asked["body"]

    files = {"file": ("statement.csv", b"date;amount\n2026-09-01;100000\n", "text/csv")}
    await owner.post(
        f"/api/v1/applications/{body['id']}/documents", data={"kind": "bank_statement"}, files=files
    )
    assert (await owner.post(f"/api/v1/applications/{body['id']}/resubmit")).json()["status"][
        "code"
    ] == "manual_review"
    assert len(await about(manager, body["id"])) == 2, "вернулась к тому, кто её ведёт"
    assert len(await about(manager2, body["id"])) == 1
