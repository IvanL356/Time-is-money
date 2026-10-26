"""Ассистент на стороннем LLM с OpenAI-совместимым API — точка подключения своего ИИ для
проверяющих (ASSISTANT_BACKEND=openai, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL; README).

Модель только разговаривает: суммы, ставки, лимиты и условия берутся из расчётов бэкенда,
которые передаются ей в системном сообщении, — сама она их не придумывает и не меняет."""

import json

from app.integrations.llm.client import chat_completion
from app.integrations.ml.need_data import DataProvider
from app.modules.consultations.domain.values import AgentReply, AgentRequest

SYSTEM_PROMPT = (
    "Ты — помощник банка для малого бизнеса в кредитном кабинете. Отвечай по-русски, кратко "
    "и по делу. Помогай выбрать одну из трёх стратегий: экспресс-кредит («Найти баланс»), "
    "оборотный кредит («Выйти в плюс») и инвестиционный кредит («Нарастить выручку»). Суммы, "
    "ставки, сроки, лимиты и платежи бери только из данных ниже — не придумывай и не меняй их. "
    "Недоступный продукт не предлагай, объясни, какое условие не выполнено. Ты не принимаешь "
    "кредитное решение: одобряет банк после заявки."
)
CONTEXT_DATA = ["company.strategy_limits", "company.applications"]


class OpenAICompatibleAgent:
    name = "openai_compatible"

    async def reply(self, request: AgentRequest, data: DataProvider | None = None) -> AgentReply:
        context = request.context.model_dump(mode="json")
        if data is not None:  # консультация о компании: расчёты лимитов и заявки — от бэкенда
            context |= await data(CONTEXT_DATA)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "system",
                "content": "Данные кабинета (JSON):\n" + json.dumps(context, ensure_ascii=False),
            },
            *({"role": message.role.value, "content": message.content} for message in request.messages),
        ]
        return AgentReply(content=await chat_completion(messages))
