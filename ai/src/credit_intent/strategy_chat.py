"""Two strategy consultation scenarios using backend-owned calculations."""

from __future__ import annotations

import re

from pydantic import ValidationError

from .calculator_context import from_messages
from .schemas import ChatPayload
from .strategies import (
    DATA_FIELD,
    StrategyLimits,
    compare,
    fetch_strategy_limits,
)
from .victor import guidance

INTRO = (
    "Я Виктор, помогу разобраться с кредитной стратегией для бизнеса. "
    "Могу сравнить три рассчитанных для вашей компании варианта или обсудить выбранный "
    "вариант из калькулятора. Выберите компанию в кабинете, а дальше напишите, что удобнее."
)


def _base(
    content: str, *, stage: str = "strategy", status: str = "awaiting_company"
) -> dict:
    return {
        "content": content,
        "assistant_name": "Виктор",
        "assistant_backend": "local",
        "stage": stage,
        "extracted": {"amount": None, "term_months": None, "purpose": None},
        "missing_fields": [],
        "unknown_fields": [],
        "strategy_status": status,
        "question_backend": "deterministic",
        "question_error": None,
        "is_credit_decision": False,
    }


def start(payload: dict) -> dict:
    return _base(
        INTRO,
        status="ready_to_compare"
        if (
            payload.get("company_id")
            or (payload.get("context") or {}).get("company")
            or (payload.get("context") or {}).get("strategy_limits")
        )
        else "awaiting_company",
    )


def _action(text: str, calculator: bool) -> str:
    if re.search(r"кто ты|как тебя зовут|тво[её] имя|представься", text, re.IGNORECASE):
        return "identity"
    if re.fullmatch(
        r"(?:привет|здравствуй(?:те)?|добрый (?:день|вечер|утро))[!.\s]*",
        text,
        re.IGNORECASE,
    ):
        return "identity"
    if re.search(
        r"погод|анекдот|стих|сериал|фильм|футбол|напиши.*код", text, re.IGNORECASE
    ):
        return "off_topic"
    if calculator:
        return "calculator"
    if re.fullmatch(
        r"(?:да|давай|давайте|конечно|хорошо|ок|окей)[!.\s]*", text, re.IGNORECASE
    ):
        return "compare"
    if re.search(
        r"кредит|стратег|калькулятор|вариант|подоб|подбор|сравн|услов|компани|бизнес|выруч|прибы|плат[её]ж|лимит|почему|объясн|расч[её]т|посмотри|помоги|выгод|лучше|подроб",
        text,
        re.IGNORECASE,
    ):
        return "compare"
    return "off_topic"


def _money(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₽"


def _number(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def _explain(result: dict) -> str:
    paragraphs = []
    winner = result["recommended"]
    if winner:
        if result["ranking_basis"] == "product_score":
            reason = "У него наибольший рейтинг среди доступных вариантов, рассчитанный backend."
        elif winner["matches_company_strategy"]:
            reason = "Отдельных рейтингов продуктов backend не передал: скоринг клиента общий. При равенстве этот вариант совпадает со стратегией компании."
        else:
            reason = "Отдельных рейтингов продуктов backend не передал: скоринг клиента общий. При равенстве выбрал меньшую известную нагрузку, затем стабильный порядок вариантов."
        paragraphs.append(
            f"Предлагаю рассмотреть «{winner['strategy_title']}» — {winner['title']}. {reason}"
        )
    elif result["status"] == "incomplete_scores":
        paragraphs.append(
            "Backend передал рейтинг не для всех доступных вариантов. Пока не буду называть один из них лучшим."
        )
    elif result["status"] == "requested_amount_above_limits":
        paragraphs.append(
            "Сумма из калькулятора превышает доступные лимиты. По этим расчётам подходящего кредита на такую сумму нет."
        )
    else:
        paragraphs.append(
            "Пока не могу рекомендовать кредит: нет варианта с полностью проверенными условиями. Недостающие показатели нужно обновить в кабинете компании."
        )
    if result["customer_score"] is not None:
        paragraphs.append(
            f"Общий скоринг клиента по данным backend: {_number(result['customer_score'])} из ста."
        )
    for p in result["products"]:
        header = f"{p['title']} — «{p['strategy_title']}». "
        if (
            p["available"]
            and p["limit"] is not None
            and p["monthly_payment"] is not None
        ):
            details = (
                f"До {_money(p['limit'])}, срок {p['term_months']} мес., "
                f"ставка {_number(p['rate'])}% годовых, платёж {_money(p['monthly_payment'])} в месяц."
            )
            if p["displayed_load"] is not None:
                details += (
                    f" Нагрузка — {_number(p['displayed_load'])}% средней прибыли."
                )
            if p["pending_checks"] or result["customer_score"] is None:
                details += " Доступность предварительная: не все проверки завершены."
            paragraphs.append(header + details)
        else:
            failed = [
                c["detail"] or c["title"]
                for c in p["checks"]
                if c["status"] == "failed"
            ]
            paragraphs.append(
                header
                + "Сейчас недоступен. "
                + ("; ".join(failed) if failed else "Подтверждённый лимит отсутствует.")
            )
    selection = result["comparison"]
    if selection:
        calculator = selection.get("calculator")
        if calculator:
            values = []
            if calculator.get("amount") is not None:
                values.append(_money(calculator["amount"]))
            if calculator.get("term_months") is not None:
                values.append(f"{calculator['term_months']} мес.")
            if calculator.get("rate") is not None:
                values.append(f"{_number(calculator['rate'])}% годовых")
            if calculator.get("monthly_payment") is not None:
                values.append(
                    f"указанный платёж {_money(calculator['monthly_payment'])}"
                )
            paragraphs.append(
                "Ваш сценарий из калькулятора: "
                + ", ".join(values)
                + ". Это не подтверждённое предложение банка."
            )
        status = selection["status"]
        if status == "best":
            paragraphs.append(
                "Ваш выбранный вариант уже первый в сравнении. Причин советовать другой по этим данным нет."
            )
        elif status == "alternative" and winner:
            paragraphs.append(
                f"Ваш вариант доступен, но по указанным критериям стоит сравнить его с «{winner['strategy_title']}»."
            )
        elif status == "needs_review":
            paragraphs.append(
                "Параметры из калькулятора отличаются от рассчитанного предложения. Это ваш сценарий, а не подтверждённые условия банка; стоит сверить отличия ниже."
            )
        elif status == "unavailable":
            paragraphs.append(
                "Выбранный вариант сейчас не прошёл все проверки. Доступную альтернативу можно рассматривать только по расчётам выше."
            )
        elif status == "selection_required":
            paragraphs.append(
                "Чтобы сравнить именно ваш вариант, передайте выбранный продукт из калькулятора."
            )
        elif status == "custom":
            paragraphs.append(
                "Расчёт из калькулятора не привязан к конкретному продукту. Сравниваю его с рассчитанным вариантом выше, не подменяя ваши параметры условиями банка."
            )
        labels = {
            "amount_above_limit": "сумма превышает рассчитанный лимит",
            "different_term": "отличается срок",
            "different_rate": "отличается ставка",
            "different_payment": "отличается платёж",
        }
        if selection["differences"]:
            paragraphs.append(
                "Отличия: "
                + "; ".join(labels[x] for x in selection["differences"])
                + "."
            )
    paragraphs.append(
        "Это предварительное сравнение по расчётам backend, не одобрение кредита. Решение принимает банк."
    )
    return "\n\n".join(paragraphs)


def reply(payload: dict) -> dict:
    request = ChatPayload.model_validate(payload)
    messages = [m.model_dump() for m in request.messages]
    text = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    calculator = request.context.calculator or from_messages(messages)
    action = _action(text, calculator is not None)
    # General questions do not trigger financial lookups or classification.
    if action in {"identity", "off_topic"}:
        part = guidance(messages, action)
        return {
            **_base(part["content"], status="conversation"),
            "question_backend": part["backend"],
            "question_error": part["error"],
            "question_mode": part.get("mode"),
        }
    if DATA_FIELD in request.denied:
        return _base(
            "Backend не разрешил передать расчёты этой компании. Проверьте доступ в кабинете; условия без разрешённых данных не покажу.",
            status="denied",
        )
    limits = None
    source = None
    state = "not_provided"
    # Explicit company lookup is authoritative over caller snapshots; failures
    # never fall back to a previous company's or stale provided calculation.
    if request.company_id is not None:
        fetched = fetch_strategy_limits(str(request.company_id))
        state = fetched["status"]
        if state == "ok":
            limits = StrategyLimits.model_validate(fetched["limits"])
            source = "backend_http"
    elif DATA_FIELD in request.provided:
        try:
            limits = StrategyLimits.model_validate(request.provided[DATA_FIELD])
            source = "backend_provided"
        except (ValidationError, TypeError):
            state = "invalid_data"
    elif request.context.strategy_limits is not None:
        limits, source = request.context.strategy_limits, "backend_context"
    if limits is None:
        if (
            request.company_id is None
            and DATA_FIELD in request.available_data
            and DATA_FIELD not in request.denied
            and DATA_FIELD not in request.provided
        ):
            return {"need_data": [DATA_FIELD]}
        if (
            not request.context.company
            and not request.company_id
            and state == "not_provided"
        ):
            part = guidance(messages, "company")
            result = _base(part["content"])
            result.update(
                question_backend=part["backend"],
                question_error=part["error"],
                question_mode=part.get("mode"),
            )
            return result
        return _base(
            "Пока не получил рассчитанные условия трёх кредитов от backend. "
            "Откройте компанию в кабинете и повторите сравнение после загрузки расчётов; "
            "придумывать ставки и лимиты не буду.",
            status=state,
            stage="strategy",
        )
    result = compare(limits, request.context.strategy, calculator)
    part = guidance(messages, action)
    response = _base(
        part["content"] + "\n\n" + _explain(result),
        status=result["status"],
        stage="ready",
    )
    response.update(
        scenario="calculator"
        if calculator or request.context.strategy
        else "recommendation",
        strategies={**result, "transport_source": source},
        question_backend=part["backend"],
        question_error=part["error"],
        question_mode=part.get("mode"),
    )
    return response
