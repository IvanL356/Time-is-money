"""Встроенный ассистент без ИИ-модели: вытаскивает из диалога сумму, срок, цель и залог, а на выбор
стратегии отвечает готовым советом по показателям компании. Работает, пока модель не подключена
(ASSISTANT_BACKEND=stub) — например, в тестах и при разработке фронтенда без модели."""

import re

from app.modules.companies.domain.constants import STRATEGY_TITLES, Strategy
from app.modules.companies.domain.rules import format_percent
from app.modules.consultations.domain.constants import (
    PURPOSE_KEYWORDS,
    STRATEGY_ADVICE,
    STRATEGY_MESSAGE,
    DialogueStage,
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
NO_COLLATERAL_RE = re.compile(r"без залога|залога нет|нет залога", re.IGNORECASE)
COLLATERAL_RE = re.compile(r"есть залог|залог есть|под залог|в залог", re.IGNORECASE)

# Что спросить, если в диалоге этого ещё нет — коды полей как у ИИ-модели
QUESTIONS = {"amount": "какая сумма нужна", "goal": "на какие цели", "term_months": "на какой срок"}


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
    if NO_COLLATERAL_RE.search(text):
        update["has_collateral"] = False
    elif COLLATERAL_RE.search(text):
        update["has_collateral"] = True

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

    async def reply(self, request: AgentRequest) -> AgentReply:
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
            return AgentReply(
                content=strategy_advice(context.company, context.strategy),
                extracted=params,
                stage=DialogueStage.STRATEGY,
            )

        missing = [
            field
            for field, value in (
                ("amount", params.amount),
                ("goal", params.purpose),
                ("term_months", params.term_months),
            )
            if value is None
        ]
        if missing:
            content = (
                "Помогу подобрать кредит. Уточните, пожалуйста: "
                + ", ".join(QUESTIONS[f] for f in missing)
                + "."
            )
            return AgentReply(
                content=content, extracted=params, stage=DialogueStage.COLLECTING, missing_fields=missing
            )
        if context.company is None:
            content = (
                "Подобрал варианты по каталогу. Сведения о бизнесе не указаны, поэтому требования "
                "к выручке и стажу не проверены."
            )
        else:
            content = f"Подобрал варианты для компании {context.company.name}:"
        return AgentReply(content=content, extracted=params, stage=DialogueStage.READY)
