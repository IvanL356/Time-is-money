"""Встроенный ассистент без LLM: вытаскивает из диалога сумму, срок и цель, а на выбор стратегии
отвечает готовым советом по показателям компании. Работает, пока ИИ-модель не подключена."""

import re

from app.modules.companies.domain.constants import STRATEGY_TITLES, Strategy
from app.modules.companies.domain.rules import format_percent
from app.modules.consultations.domain.constants import (
    PURPOSE_KEYWORDS,
    STRATEGY_ADVICE,
    STRATEGY_MESSAGE,
    MessageRole,
)
from app.modules.consultations.domain.values import (
    AgentCompanyContext,
    AgentReply,
    AgentRequest,
    ExtractedLoanParams,
)

AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(млн|миллион\w*|тыс\w*|т\.р|₽|руб\w*)", re.IGNORECASE)
TERM_RE = re.compile(r"(\d+)\s*(мес\w*|год\w*|лет)", re.IGNORECASE)
MULTIPLIERS = {"млн": 1_000_000, "мил": 1_000_000, "тыс": 1_000, "т.р": 1_000}


def extract_loan_params(text: str, params: ExtractedLoanParams) -> ExtractedLoanParams:
    text = text.lower()
    update: dict = {}

    if match := AMOUNT_RE.search(text):
        number, unit = float(match.group(1).replace(",", ".")), match.group(2)
        update["amount"] = int(number * MULTIPLIERS.get(unit[:3], 1))
    if match := TERM_RE.search(text):
        value, unit = int(match.group(1)), match.group(2)
        update["term_months"] = value if unit.startswith("мес") else value * 12
    for purpose, keywords in PURPOSE_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            update["purpose"] = purpose
            break

    return params.model_copy(update=update)


def strategy_message(strategy: Strategy) -> str:
    return STRATEGY_MESSAGE.format(title=STRATEGY_TITLES[strategy])


def strategy_advice(company: AgentCompanyContext, strategy: Strategy) -> str:
    """Совет по выбранной стратегии с учётом вида деятельности и ПМкМ компании."""
    parts = [f"{company.name} — {company.activity.lower()}."]
    if pmkm := [format_percent(month.pmkm) for month in company.finances if month.pmkm is not None]:
        parts.append(f"ПМкМ за последние месяцы: {', '.join(pmkm)}.")
    recommended = company.recommended_strategy
    if recommended is None:
        parts.append("Данных о прибыли пока мало, поэтому совет общий.")
    elif recommended != strategy:
        parts.append(
            f"По ПМкМ компании больше подходит «{STRATEGY_TITLES[recommended]}», но разберём выбранную."
        )
    parts.append(f"Стратегия «{STRATEGY_TITLES[strategy]}»: {STRATEGY_ADVICE[strategy]}")
    parts.append("Если под неё нужен кредит, напишите сумму, срок и на что он нужен.")
    return " ".join(parts)


class StubAgent:
    name = "stub_v0"

    async def reply(self, request: AgentRequest, data=None) -> AgentReply:
        params = ExtractedLoanParams()
        for message in request.messages:
            if message.role == MessageRole.USER:
                params = extract_loan_params(message.content, params)

        # Последнее сообщение — нажатая кнопка стратегии: отвечаем советом, а не уточнениями
        context = request.context
        if (
            context.strategy
            and context.company
            and request.messages
            and request.messages[-1].content == strategy_message(context.strategy)
        ):
            return AgentReply(content=strategy_advice(context.company, context.strategy), extracted=params)

        missing = []
        if params.amount is None:
            missing.append("какая сумма нужна")
        if params.purpose is None:
            missing.append("на какие цели")
        if params.term_months is None:
            missing.append("на какой срок")

        if missing:
            content = (
                f"{context.user_name}, помогу подобрать кредит. Уточните, пожалуйста: {', '.join(missing)}."
            )
        elif context.company is None:
            content = (
                "Чтобы подобрать кредит, начните консультацию с выбранной компанией — "
                "мне нужны её выручка и прибыль по месяцам."
            )
        else:
            content = f"Подобрал варианты для компании {context.company.name}:"
        return AgentReply(content=content, extracted=params)
