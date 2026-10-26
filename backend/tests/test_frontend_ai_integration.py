"""Стыковка с фронтендом и ИИ «Виктор» (frontend/, ai/): старые адреса /api и /assistant,
демо-доступ без токена, ручки из BACKEND_TASKS.md, расчёты лимитов для модели и точка
подключения стороннего LLM с OpenAI-совместимым API."""

import json
import os

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import Environment, settings
from app.core.middleware import LegacyPathMiddleware
from app.integrations.llm.client import chat_completion
from app.integrations.llm.config import LLMConfig
from app.integrations.ml.errors import MLUnavailable
from app.main import app, create_app
from app.modules.consultations.application.agents import FallbackAgent, get_agent
from app.modules.consultations.domain.stub_agent import StubAgent
from app.modules.consultations.infrastructure.model_agent import ModelAgent
from app.modules.consultations.infrastructure.openai_agent import OpenAICompatibleAgent
from app.modules.identity.infrastructure.config import auth_settings
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_ai import ScriptedModel
from tests.test_decisions import SPECS, submit_scenario

PASSWORD = os.environ["DEMO_USER_PASSWORD"]


@pytest.fixture
async def owner(client: AsyncClient):
    async with await login(client, f"owner@{TEST_DOMAIN}", PASSWORD) as c:
        yield c


@pytest.fixture
async def manager(client: AsyncClient):
    async with await login(client, f"manager@{TEST_DOMAIN}", PASSWORD) as c:
        yield c


@pytest.fixture
def demo_access(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(auth_settings, "DEMO_OPEN_ACCESS", True)


@pytest.fixture
def agent_is():
    def use(agent):
        app.dependency_overrides[get_agent] = lambda: agent
        return agent

    yield use
    app.dependency_overrides.pop(get_agent, None)


# --- Адреса фронтенда ------------------------------------------------------------------------


def test_legacy_paths_lead_to_versioned_api():
    rewrite = LegacyPathMiddleware(app, api_prefix="/api/v1").rewrite
    assert rewrite("/api/companies") == "/api/v1/companies"
    assert rewrite("/api/v1/companies") == "/api/v1/companies"
    assert rewrite("/assistant/chats") == "/api/v1/assistant/chats"
    assert rewrite("/api/assistant/guest-session") == "/api/v1/assistant/guest-session"
    assert rewrite("/health") == "/health" and rewrite("/docs") == "/docs"
    assert LegacyPathMiddleware(app, api_prefix="/api").rewrite("/api/companies") == "/api/companies"


async def test_frontend_reads_companies_by_slug(owner: AsyncClient):
    companies = (await owner.get("/api/companies")).json()
    assert companies and all(company["slug"] == company["id"] for company in companies)
    resp = await owner.get(f"/api/companies/{companies[0]['slug']}/finances")
    assert resp.status_code == 200 and resp.json()["company_id"] == companies[0]["id"]


# --- Демо-доступ -----------------------------------------------------------------------------


async def test_without_token_is_401_unless_demo(client: AsyncClient):
    assert (await client.get("/api/companies")).status_code == 401


async def test_demo_access_acts_as_test_accounts(client: AsyncClient, demo_access):
    companies = (await client.get("/api/companies")).json()
    assert {company["name"] for company in companies} >= {spec.name for spec in SPECS.values()}
    assert (await client.get("/api/bank/applications")).status_code == 200, "очередь — от менеджера"
    assert (await client.get("/api/bank/audit")).status_code == 200, "журнал — от аналитика"
    assert (await client.get("/api/bank/rules")).status_code == 200


async def test_real_token_wins_over_demo(client: AsyncClient, demo_access, owner: AsyncClient):
    resp = await owner.get("/api/bank/applications")
    assert (resp.status_code, resp.json()["code"]) == (403, "bank_staff_only")


def test_demo_access_is_refused_on_server(monkeypatch: pytest.MonkeyPatch, demo_access):
    monkeypatch.setattr(settings, "ENVIRONMENT", Environment.PRODUCTION)
    monkeypatch.setattr(auth_settings, "JWT_SECRET", "x" * 40)
    with pytest.raises(RuntimeError, match="DEMO_OPEN_ACCESS"):
        create_app()


# --- Ручки из BACKEND_TASKS.md -----------------------------------------------------------------


async def test_delete_uploaded_document(owner: AsyncClient):
    spec = SPECS[1].scenario.request
    company = next(c for c in (await owner.get("/api/companies")).json() if c["name"] == SPECS[1].name)
    draft = (
        await owner.post(
            f"/api/companies/{company['slug']}/applications",
            json={"product_slug": spec.product_slug, "amount": spec.amount, "term_months": spec.term_months},
        )
    ).json()
    url = f"/api/applications/{draft['id']}/documents"
    uploaded = (
        await owner.post(url, data={"kind": "other"}, files={"file": ("note.txt", b"text", "text/plain")})
    ).json()

    assert (await owner.delete(f"{url}/{uploaded['id']}")).status_code == 204
    assert (await owner.get(url)).json() == []
    resp = await owner.delete(f"{url}/{uploaded['id']}")
    assert (resp.status_code, resp.json()["code"]) == (404, "document_not_found")


async def test_documents_are_locked_after_submit(owner: AsyncClient):
    body = await submit_scenario(owner, 1)
    accepted = (await owner.post(f"/api/applications/{body['id']}/accept", json={})).json()
    bank_doc = accepted["documents"][0]
    resp = await owner.delete(f"/api/applications/{body['id']}/documents/{bank_doc['id']}")
    assert (resp.status_code, resp.json()["code"]) == (409, "application_not_editable")


async def test_sign_without_hashes_signs_current_documents(owner: AsyncClient):
    body = await submit_scenario(owner, 1)
    await owner.post(f"/api/applications/{body['id']}/accept", json={})
    signed = await owner.post(f"/api/applications/{body['id']}/sign", json={})
    assert signed.status_code == 200 and signed.json()["status"]["code"] == "disbursed"


async def test_manager_decision_with_comment_only(owner: AsyncClient, manager: AsyncClient):
    """Фронтенд присылает только исход и обоснование: условия — из расчёта политики, вопрос
    клиенту — из обоснования."""
    countered = await submit_scenario(owner, 2)
    offer = countered["decision"]["offer"]
    await owner.post(f"/api/applications/{countered['id']}/escalate", json={})
    bank_url = f"/api/bank/applications/{countered['id']}"
    await manager.post(f"{bank_url}/take", json={})
    resp = await manager.post(
        f"{bank_url}/decision",
        json={"outcome": "approve_with_changes", "comment": "Согласуем расчёт политики"},
    )
    assert resp.status_code == 200, resp.text
    decision = (await owner.get(f"/api/applications/{countered['id']}")).json()["decision"]
    assert decision["offer"]["amount"] == offer["amount"]

    manual = await submit_scenario(owner, 4)
    bank_url = f"/api/bank/applications/{manual['id']}"
    await manager.post(f"{bank_url}/take", json={})
    comment = "Пришлите выписку по счёту за полгода"
    await manager.post(f"{bank_url}/decision", json={"outcome": "request_info", "comment": comment})
    body = (await owner.get(f"/api/applications/{manual['id']}")).json()
    assert body["status"]["code"] == "needs_info"
    assert [item["message"] for item in body["info_request"]["items"]] == [comment]


# --- Ассистент: адреса фронтенда и «Виктор» ------------------------------------------------------


async def test_guest_session_only_on_demo_stand(client: AsyncClient):
    resp = await client.post("/assistant/guest-session", json={})
    assert (resp.status_code, resp.json()["code"]) == (403, "guest_session_disabled")


async def test_guest_chat_like_frontend(client: AsyncClient, demo_access):
    """Как src/api/assistant.ts: гостевая сессия → диалог о компании → сообщение."""
    session = (await client.post("/assistant/guest-session", json={})).json()
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    company = (await client.get("/api/companies", headers=headers)).json()[0]
    chat = await client.post("/assistant/chats", json={"company_id": company["id"]}, headers=headers)
    assert chat.status_code == 201
    resp = await client.post(
        f"/assistant/chats/{chat.json()['id']}/messages", json={"content": "Привет"}, headers=headers
    )
    assert resp.status_code == 200 and resp.json()["assistant_message"]["content"]


async def test_victor_gets_strategy_limits_and_returns_cards(owner: AsyncClient, agent_is):
    """«Виктор» просит расчёты через need_data, бэкенд выдаёт их по своей компании, карточки
    стратегий из ответа доходят до фронтенда в payload."""
    strategies = {"recommended": "express-loan", "products": []}
    model = agent_is(
        FallbackAgent(
            ModelAgent(
                ScriptedModel(
                    {"need_data": ["company.strategy_limits"]},
                    {
                        "content": "Советую экспресс-кредит",
                        "extracted": {"amount": None, "term_months": None, "purpose": None},
                        "strategies": strategies,
                        "assistant_name": "Виктор",
                    },
                )
            ),
            StubAgent(),
        )
    )
    company = (await owner.get("/api/companies")).json()[0]
    chat = (await owner.post("/api/consultations", json={"company_id": company["id"]})).json()
    resp = await owner.post(f"/api/consultations/{chat['id']}/messages", json={"content": "Что выбрать?"})

    payload = resp.json()["assistant_message"]["payload"]
    assert (payload["strategies"], payload["assistant_name"]) == (strategies, "Виктор")
    _task, second = model.primary.transport.sent[1]
    limits = (await owner.get(f"/api/companies/{company['id']}/recommendations/strategy-limits")).json()
    assert second["provided"]["company.strategy_limits"] == limits
    assert "company.strategy_limits" in model.primary.transport.sent[0][1]["available_data"]


# --- Сторонний LLM (OpenAI-совместимый API) ------------------------------------------------------


def provider(reply: dict | None = None, status: int = 200, seen: list | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=reply or {})

    return httpx.MockTransport(handle)


CONFIG = LLMConfig(LLM_BASE_URL="https://llm.example/v1/", LLM_API_KEY="test-key", LLM_MODEL="open-model")


async def test_openai_compatible_request():
    seen: list[httpx.Request] = []
    answer = {"choices": [{"message": {"role": "assistant", "content": " Здравствуйте "}}]}
    text = await chat_completion([{"role": "user", "content": "Привет"}], CONFIG, provider(answer, seen=seen))
    assert text == "Здравствуйте"
    request = seen[0]
    assert str(request.url) == "https://llm.example/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-key"
    assert json.loads(request.content)["model"] == "open-model"


async def test_openai_provider_errors_mean_unavailable():
    with pytest.raises(MLUnavailable):
        await chat_completion([], LLMConfig(), provider())  # не настроен
    with pytest.raises(MLUnavailable):
        await chat_completion([], CONFIG, provider(status=500))


async def test_unconfigured_provider_falls_back_to_builtin_assistant(owner: AsyncClient, agent_is):
    agent_is(FallbackAgent(OpenAICompatibleAgent(), StubAgent()))
    chat = (await owner.post("/api/consultations", json={})).json()
    resp = await owner.post(f"/api/consultations/{chat['id']}/messages", json={"content": "Привет"})
    assert resp.status_code == 200 and resp.json()["assistant_message"]["payload"]["fallback"] is True


# --- Новая версия фронтенда ----------------------------------------------------------------------


async def test_queue_row_has_frontend_fields(owner: AsyncClient, manager: AsyncClient):
    body = await submit_scenario(owner, 4)
    queue = (await manager.get("/api/bank/applications", params={"assignee": "any"})).json()
    row = next(item for item in queue if item["id"] == body["id"])
    assert (row["risk"], row["status_title"]) == (row["grade"], row["status"]["title"])
    card = (await manager.get(f"/api/bank/applications/{body['id']}")).json()
    assert card["risk"]["grade"] == row["grade"], "в карточке risk — подробная оценка"


async def test_model_request_fits_victor_limits():
    """Пределы запроса «Виктора»: не больше 30 сообщений, до 4000 символов, без пустых."""
    from app.modules.consultations.domain.values import AgentContext, AgentMessage, AgentRequest

    model = ScriptedModel({"content": "ok"})
    messages = [AgentMessage(role="user", content="x" * 5000)] + [
        AgentMessage(role="assistant" if n % 2 else "user", content=f"m{n}") for n in range(40)
    ]
    await ModelAgent(model).reply(
        AgentRequest(messages=messages, context=AgentContext(user_name="Иван", company=None))
    )
    sent = model.sent[0][1]["messages"]
    assert len(sent) == 30 and sent[-1]["content"] == "m39"
    assert all(0 < len(message["content"]) <= 4000 for message in sent)
