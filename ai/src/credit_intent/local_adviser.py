"""Explain local predictions and database products with transparent rules.

This module is not a generative model. Product identities and conditions are
read from the validated catalog; it never decides whether a loan is approved.
"""

from __future__ import annotations

from pydantic import ValidationError

from .catalog import CatalogProduct
from .schemas import CompanyContext


def _number(value: float) -> str:
    if isinstance(value, float) and not value.is_integer():
        return str(value)
    return f"{int(value):,}".replace(",", " ")


def _product_line(product: CatalogProduct) -> str:
    name = " ".join(product.name.split())[:200]
    return (
        f"«{name}»: сумма от {_number(product.min_amount)} до "
        f"{_number(product.max_amount)} ₽, срок от {product.min_term_months} до "
        f"{product.max_term_months} мес., ставка от {_number(product.rate_from)} "
        f"до {_number(product.rate_to)}% по каталогу"
    )


def consult(text: str, intent_payload: dict) -> dict:
    """Produce a grounded AgentPayload without an API key or network calls."""
    intent = intent_payload.get("intent") or "consultation"
    response = {
        "question": "",
        "followups": [],
        "suggested_intent": intent,
        "reason": "Локальное объяснение результата подбора по правилам.",
        "provider": "local_rules",
        "model": None,
        "status": "ok",
        "referenced_product_ids": [],
        "error": None,
    }
    if intent_payload.get("needs_clarification") or intent == "consultation":
        response["question"] = (
            "Уточните, на что именно нужны деньги: закупка товара, покупка оборудования, "
            "кассовый разрыв или замена действующего кредита?"
        )
        response["reason"] = "Локальная модель не определила цель достаточно уверенно."
        return response

    catalog = intent_payload.get("catalog")
    status = catalog.get("status") if isinstance(catalog, dict) else None
    messages = {
        None: "Поиск в каталоге отключён. Условия кредитных продуктов не проверены.",
        "not_configured": "Каталог кредитных продуктов не подключён. Данные запроса собраны, но варианты пока не проверены.",
        "unavailable": "Каталог кредитных продуктов временно недоступен. Повторите подбор после восстановления подключения.",
        "no_matches": "В подключённом каталоге нет продуктов, подходящих под указанные параметры. Можно уточнить сумму, срок или цель финансирования.",
        "needs_clarification": "Для поиска продуктов уточните конкретную цель финансирования.",
    }
    if status in messages:
        response["question"] = messages[status]
        return response
    if status != "ok" or not isinstance(catalog.get("products"), list):
        response["question"] = (
            "Не удалось проверить ответ каталога. Условия продуктов не подтверждены."
        )
        return response

    try:
        products = [
            CatalogProduct.model_validate(product) for product in catalog["products"]
        ]
    except ValidationError:
        response["question"] = (
            "Не удалось проверить данные каталога. Условия продуктов не подтверждены."
        )
        return response
    if not products:
        response["question"] = (
            "Каталог не вернул подходящих продуктов. Уточните параметры финансирования."
        )
        return response

    shown = products[:3]
    response["referenced_product_ids"] = [str(product.id) for product in shown]
    response["question"] = (
        "По указанным параметрам в каталоге найдены варианты. "
        + "; ".join(_product_line(product) for product in shown)
        + ". Это предварительный подбор, не одобрение кредита. "
        "Банк проверит сведения и окончательные условия."
    )
    required_business = ("legal_form", "industry", "business_age_months", "collateral")
    slots = intent_payload.get("slots") or {}
    if any(slots.get(field) is None for field in required_business) or (
        slots.get("annual_revenue") is None and slots.get("monthly_revenue") is None
    ):
        response["question"] += (
            " Часть сведений о бизнесе неизвестна; связанные с ними ограничения "
            "нельзя считать проверенными."
        )
    return response


def strategy_reply(context: dict) -> str:
    """Explain a selected strategy using only the supplied financial facts."""
    strategies = {
        "profitability": (
            "Для повышения прибыльности сопоставьте постоянные расходы с выручкой "
            "и проверьте маржинальность основных товаров или услуг. Перед новым "
            "кредитом оцените, покрывает ли денежный поток будущий платёж."
        ),
        "growth": (
            "Для роста определите, какие вложения увеличат продажи или производительность. "
            "Сравните ожидаемые поступления, расходы и срок возврата вложений; "
            "сохраните запас средств на текущие платежи."
        ),
        "balance": (
            "Для сбалансированного развития сопоставьте вложения в рост с текущими "
            "обязательствами. Планируйте платежи по срокам поступлений и сохраняйте "
            "резерв на непредвиденные расходы."
        ),
    }
    selected = context.get("strategy")
    advice = strategies.get(selected, strategies["balance"])
    raw = context.get("company")
    if not raw:
        return "Финансовых данных компании пока нет. " + advice
    try:
        company = CompanyContext.model_validate(raw)
    except ValidationError:
        return "Финансовые данные компании не удалось проверить. " + advice
    intro = _company_intro(company)
    if not company.finances:
        return intro + "Помесячных финансовых данных компании пока нет. " + advice
    profits = [month.profit for month in company.finances]
    total = sum(profits)
    fact = (
        "В переданных месяцах совокупная прибыль положительная. "
        if total > 0
        else "В переданных месяцах совокупный финансовый результат отрицательный. "
        if total < 0
        else "В переданных месяцах совокупный финансовый результат нулевой. "
    )
    recommended = company.recommended_strategy
    if recommended and selected in STRATEGY_TITLES and recommended != selected:
        # The backend's rule over month-to-month profit; say so instead of silently agreeing.
        fact += (
            f"По динамике прибыли бэкенд советует стратегию «{STRATEGY_TITLES[recommended]}», "
            f"но разберём выбранную «{STRATEGY_TITLES[selected]}». "
        )
    return intro + fact + advice + " Это ориентир для планирования, а не кредитное решение."


STRATEGY_TITLES = {
    "profitability": "Выйти в плюс",
    "growth": "Нарастить выручку",
    "balance": "Найти баланс",
}


def _company_intro(company: CompanyContext) -> str:
    """Name and activity come from the trusted backend snapshot, never from dialogue."""
    name = " ".join((company.name or "").split())[:120]
    activity = " ".join((company.activity or company.industry or "").split())[:120]
    if name and activity:
        return f"{name} — {activity.lower()}. "
    return f"{name}. " if name else ""
