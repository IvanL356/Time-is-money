"""ИИ — только поверх готового решения и только через бэкенд: протокол need_data, пересказ
решения (шаблон по умолчанию, модель — если включена), запасные ответы вместо 502.

Модель подменяется транспортом со сценарием ответов: так видно, что именно ей отправили."""

import copy
import json
import os

import pytest
from httpx import AsyncClient

from app.integrations.ml.contracts import MLTask
from app.integrations.ml.errors import MLBadResponse, MLUnavailable
from app.integrations.ml.need_data import exchange_with_data
from app.main import app
from app.modules.applications.application import explanations
from app.modules.applications.infrastructure.model_explainer import ModelExplainer
from app.modules.consultations.application.agents import FallbackAgent, get_agent
from app.modules.consultations.domain.stub_agent import StubAgent
from app.modules.consultations.infrastructure.model_agent import ModelAgent
from app.modules.decisions.application import services as decisions
from app.modules.recommendations.application.scorers import FallbackScorer, get_scorer
from app.modules.recommendations.domain.rule_based_scorer import RuleBasedScorer
from app.modules.recommendations.infrastructure.model_scorer import ModelScorer
from app.modules.scoring.application import services as scoring
from synthetic.specs import TEST_DOMAIN
from tests.conftest import login
from tests.test_applications import company_id
from tests.test_decisions import submit_scenario

PASSWORD = os.environ["DEMO_USER_PASSWORD"]


class ScriptedModel:
    """Транспорт до «модели» со сценарием: ответы по очереди, исключение — сбой модели."""

    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    async def exchange(self, task: MLTask, payload: dict) -> dict:
        self.sent.append((task, copy.deepcopy(payload)))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
async def owner(client: AsyncClient):
    async with await login(client, f"owner@{TEST_DOMAIN}", PASSWORD) as c:
        yield c


@pytest.fixture
def explainer_returns():
    """Включить «модель» для пересказа решения на время теста."""

    def use(model: ScriptedModel) -> ScriptedModel:
        app.dependency_overrides[explanations.get_explainer] = lambda: ModelExplainer(model)
        return model

    yield use
    app.dependency_overrides.pop(explanations.get_explainer, None)


# --- need_data -------------------------------------------------------------------------------------


async def test_need_data_gives_only_allowed_fields():
    asked = []

    async def provide(fields):
        asked.append(fields)
        return {field: f"данные {field}" for field in fields}

    model = ScriptedModel({"need_data": ["company.finances", "company.inn"]}, {"text": "готово"})
    answer = await exchange_with_data(
        model, MLTask.EXPLAIN, {"x": 1}, allowed=frozenset({"company.finances"}), provide=provide
    )
    assert answer == {"text": "готово"}
    assert asked == [["company.finances"]], "ИНН бэкенд не читает и не отдаёт"
    _, second = model.sent[1]
    assert second == {
        "x": 1,
        "provided": {"company.finances": "данные company.finances"},
        "denied": ["company.inn"],
    }


async def test_need_data_rounds_are_limited():
    async def provide(fields):
        return {field: 1 for field in fields}

    endless = ScriptedModel(*[{"need_data": ["a"]}] * 3)
    with pytest.raises(MLBadResponse):
        await exchange_with_data(
            endless, MLTask.EXPLAIN, {}, allowed=frozenset({"a"}), provide=provide, max_rounds=2
        )
    assert len(endless.sent) == 3, "первый запрос и два раунда за данными"
    broken = ScriptedModel({"need_data": "всё"})
    with pytest.raises(MLBadResponse):
        await exchange_with_data(broken, MLTask.EXPLAIN, {}, allowed=frozenset(), provide=provide)


# --- Пересказ решения ------------------------------------------------------------------------------


async def test_template_explanation_by_default(owner: AsyncClient):
    body = await submit_scenario(owner, 1)
    explanation = (await owner.get(f"/api/v1/applications/{body['id']}/decision/explanation")).json()
    assert (explanation["source"], explanation["fallback"]) == ("template", False)
    assert explanation["text"].startswith(
        "Банк предварительно одобрил кредит «Кредит на пополнение оборотных средств»: 5 000 000 ₽"
    )
    assert (
        "Что повлияло на решение" in explanation["text"] and "Предложение действует до" in explanation["text"]
    )

    rejected = await submit_scenario(owner, 5)
    text = (await owner.get(f"/api/v1/applications/{rejected['id']}/decision/explanation")).json()["text"]
    assert text.startswith("Сейчас банк не может выдать кредит") and "просрочка 120 дн." in text
    assert "Что поможет повысить шансы" in text

    draft = (
        await owner.post(
            f"/api/v1/companies/{await company_id(owner, 'ООО «Северный Хлеб»')}/applications", json={}
        )
    ).json()
    resp = await owner.get(f"/api/v1/applications/{draft['id']}/decision/explanation")
    assert (resp.status_code, resp.json()["code"]) == (409, "decision_not_ready")


async def test_model_explains_with_requested_data(
    owner: AsyncClient, explainer_returns, stranger: AsyncClient
):
    body = await submit_scenario(owner, 2)  # встречное предложение
    model = explainer_returns(
        ScriptedModel(
            {"need_data": ["company.finances", "company.inn"]},
            {"text": "Банк предлагает меньше, потому что…"},
        )
    )
    url = f"/api/v1/applications/{body['id']}/decision/explanation"
    explanation = (await owner.get(url)).json()
    assert (explanation["source"], explanation["text"]) == ("model", "Банк предлагает меньше, потому что…")

    (task, first), (_, second) = model.sent
    assert task == MLTask.EXPLAIN and first["decision"]["outcome"] == "approved_with_changes"
    assert first["template"].startswith("Банк готов выдать кредит, но на других условиях")
    sent = json.dumps(first, ensure_ascii=False)
    assert body["company_name"] not in sent and "0003045200" not in sent, "ни названия, ни ИНН — модели"
    assert len(second["provided"]["company.finances"]) == 6 and second["denied"] == ["company.inn"]

    again = (await owner.get(url)).json()
    assert again["text"] == explanation["text"] and model.answers == [], "второй раз модель не нужна"
    assert (await stranger.get(url)).status_code == 404


async def test_template_when_model_is_down(owner: AsyncClient, explainer_returns):
    body = await submit_scenario(owner, 1)
    explainer_returns(ScriptedModel(MLUnavailable()))
    explanation = (await owner.get(f"/api/v1/applications/{body['id']}/decision/explanation")).json()
    assert (explanation["source"], explanation["fallback"]) == ("template", True)
    assert explanation["text"].startswith("Банк предварительно одобрил")


# --- Запасные ответы вместо 502 ----------------------------------------------------------------------


async def test_recommendations_fall_back_to_rules(demo_client: AsyncClient, companies: dict):
    rules = RuleBasedScorer(scoring.active_ruleset(), decisions.active_policy())
    app.dependency_overrides[get_scorer] = lambda: FallbackScorer(
        ModelScorer(ScriptedModel(MLUnavailable())), rules
    )
    try:
        resp = await demo_client.post(
            f"/api/v1/companies/{companies['ООО «СтройДом»']['id']}/recommendations",
            json={"amount": 3_000_000, "term_months": 24, "purpose": "working_capital"},
        )
    finally:
        app.dependency_overrides.pop(get_scorer)
    assert resp.status_code == 200 and resp.json()["scorer"] == "rule_based_v1_fallback"
    assert resp.json()["items"], "подбор работает и без модели"


async def test_chat_model_asks_for_company_applications(owner: AsyncClient):
    application = await submit_scenario(owner, 3)  # «ТехноСклад»: нужны уточнения
    model = ScriptedModel(
        {"need_data": ["company.applications", "users.passwords"]},
        {"content": "Банк ждёт от вас отчётность и описание залога.", "extracted": {}},
    )
    app.dependency_overrides[get_agent] = lambda: FallbackAgent(ModelAgent(model), StubAgent())
    try:
        chat = (
            await owner.post("/api/v1/consultations", json={"company_id": application["company_id"]})
        ).json()
        resp = await owner.post(
            f"/api/v1/consultations/{chat['id']}/messages", json={"content": "Что с моей заявкой?"}
        )
    finally:
        app.dependency_overrides.pop(get_agent)
    assert resp.json()["assistant_message"]["content"] == "Банк ждёт от вас отчётность и описание залога."
    (_, first), (_, second) = model.sent
    assert first["available_data"] == ["company.applications", "company.strategy_limits"]
    mine = next(
        item for item in second["provided"]["company.applications"] if item["number"] == application["number"]
    )
    assert mine["status"] == "Нужны уточнения" and second["denied"] == ["users.passwords"]
