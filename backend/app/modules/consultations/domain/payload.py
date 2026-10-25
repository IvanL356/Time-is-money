"""Что видит фронтенд в assistant_message.payload. Чистые функции: без БД и сети.

Формат — как в README фронтенда (раздел «API-контракт»): extracted, business, decision.missing,
recommendations.items. Все поля необязательные: фронт показывает только то, что пришло.
"""

from app.modules.consultations.domain.constants import FIELD_LABELS, PURPOSE_LABELS
from app.modules.consultations.domain.values import AgentReply


def field_labels(fields: list[str]) -> list[str]:
    return [FIELD_LABELS.get(field, field) for field in fields]


def reply_payload(agent: str, reply: AgentReply, business: dict | None, recommendations: dict | None) -> dict:
    extracted = reply.extracted
    # Пока модель не определила категорию, показываем цель словами клиента
    purpose = PURPOSE_LABELS[extracted.purpose] if extracted.purpose else reply.goal
    payload = {
        "agent": agent,
        "stage": reply.stage.value if reply.stage else None,
        "extracted": {
            "amount": extracted.amount,
            "term_months": extracted.term_months,
            "purpose": purpose,
            "purpose_code": extracted.purpose.value if extracted.purpose else None,
            "has_collateral": extracted.has_collateral,
        },
        "business": business,
        "decision": {
            "missing": field_labels(reply.missing_fields),
            "unknown": field_labels(reply.unknown_fields),
        },
    }
    if recommendations is not None:
        payload["recommendations"] = recommendations
    return payload
