"""О каких переходах заявки сообщать и какими словами. Доставляет модуль notifications.

Клиенту — о том, что важно ему: банк просит дополнить, есть предложение, отказ, заявку смотрит
менеджер. О коротких автоматических шагах (проверка, сбор сведений, скоринг) не сообщаем —
их видно на шкале статусов. Менеджерам — о заявке в очереди ручной проверки.
"""

from dataclasses import dataclass

from app.modules.applications.domain.constants import ApplicationStatus
from app.modules.applications.domain.statuses import STATUS_INFO
from app.modules.notifications.domain.constants import NotificationKind

S, K = ApplicationStatus, NotificationKind


@dataclass(frozen=True)
class NoticeText:
    kind: NotificationKind
    title: str  # {number} — номер заявки
    with_comment: bool = False  # показать причину перехода: что дополнить, почему отказ


CLIENT_NOTICES: dict[ApplicationStatus, NoticeText] = {
    S.SUBMITTED: NoticeText(K.STATUS_CHANGED, "Заявка {number} отправлена в банк"),
    S.NEEDS_INFO: NoticeText(K.ACTION_REQUIRED, "Банк просит дополнить заявку {number}", with_comment=True),
    S.MANUAL_REVIEW: NoticeText(K.STATUS_CHANGED, "Заявку {number} рассматривает менеджер банка"),
    S.PRE_APPROVED: NoticeText(K.ACTION_REQUIRED, "Заявка {number} предварительно одобрена"),
    S.PRE_APPROVED_WITH_CHANGES: NoticeText(
        K.ACTION_REQUIRED, "Банк предлагает другие условия по заявке {number}", with_comment=True
    ),
    S.REJECTED: NoticeText(K.STATUS_CHANGED, "По заявке {number} — отказ", with_comment=True),
    S.OFFER_ACCEPTED: NoticeText(K.STATUS_CHANGED, "Условия по заявке {number} приняты"),
    S.DOCUMENTS_READY: NoticeText(K.ACTION_REQUIRED, "Документы по заявке {number} готовы к подписанию"),
    S.SIGNED: NoticeText(K.STATUS_CHANGED, "Документы по заявке {number} подписаны"),
    S.DISBURSED: NoticeText(K.STATUS_CHANGED, "Кредит по заявке {number} выдан"),
    S.CANCELLED: NoticeText(K.STATUS_CHANGED, "Заявка {number} отозвана", with_comment=True),
    S.EXPIRED: NoticeText(K.STATUS_CHANGED, "Заявка {number} закрыта: истёк срок"),
}


def client_notice(status: ApplicationStatus, number: str, comment: str | None) -> tuple[K, str, str] | None:
    """(вид, заголовок, текст) для участников компании или None — сообщать не о чем."""
    text = CLIENT_NOTICES.get(status)
    if text is None:
        return None
    next_step = STATUS_INFO[status].next_step
    body = f"{comment}\n{next_step}" if text.with_comment and comment else next_step
    return text.kind, text.title.format(number=number), body


def review_notice(number: str, company: str, comment: str | None) -> tuple[K, str, str]:
    """Менеджеру: заявка ждёт ручной проверки — и почему."""
    title = f"Заявка {number} ждёт ручной проверки" + (f" — {company}" if company else "")
    return K.REVIEW_QUEUE, title, comment or "Автоматическое решение невозможно — нужна проверка менеджера."
