"""«Что дальше»: шаги от текущего до выдачи кредита — кто действует и сколько это обычно занимает.

Шкала статусов (progress) показывает пройденное; этот список — что впереди. Клиент без
банковского опыта видит весь оставшийся путь и свой следующий шаг со сроком.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.modules.applications.domain.constants import ApplicationStatus, Party

S = ApplicationStatus


class Milestone(StrEnum):
    SEND = "send"
    ANSWER = "answer"
    REVIEW = "review"
    OFFER = "offer"
    DOCUMENTS = "documents"
    SIGN = "sign"
    DISBURSE = "disburse"


@dataclass(frozen=True)
class MilestoneInfo:
    title: str
    description: str
    waiting_for: Party
    expected: str | None  # сколько обычно занимает; {decision_days}, {offer_days} — из продукта и политики


MILESTONES: dict[Milestone, MilestoneInfo] = {
    Milestone.SEND: MilestoneInfo(
        "Отправить заявку",
        "Заполните шаги формы — данные компании уже подставлены из профиля.",
        Party.CLIENT,
        None,
    ),
    Milestone.ANSWER: MilestoneInfo(
        "Дополнить заявку",
        "Добавьте то, что просит банк, и отправьте заявку снова.",
        Party.CLIENT,
        None,
    ),
    Milestone.REVIEW: MilestoneInfo(
        "Проверка и решение банка",
        "Банк проверит заявку, получит сведения из реестров и бюро кредитных историй, оценит риск "
        "и примет решение.",
        Party.BANK,
        "Обычно — несколько минут; если решение примет менеджер — до {decision_days} раб. дн.",
    ),
    Milestone.OFFER: MilestoneInfo(
        "Принять предложение",
        "Проверьте условия банка: сумму, срок, ставку и платёж — и примите их.",
        Party.CLIENT,
        "Предложение действует {offer_days} дн.",
    ),
    Milestone.DOCUMENTS: MilestoneInfo(
        "Документы",
        "Банк сформирует кредитный договор и график платежей.",
        Party.SYSTEM,
        "Сразу после принятия условий.",
    ),
    Milestone.SIGN: MilestoneInfo(
        "Подписать документы",
        "Подпишите договор и график в кабинете (в прототипе подписание смоделировано).",
        Party.CLIENT,
        None,
    ),
    Milestone.DISBURSE: MilestoneInfo(
        "Выдача кредита",
        "Деньги поступят на счёт компании (в прототипе выдача смоделирована).",
        Party.SYSTEM,
        "Сразу после подписания.",
    ),
}

PATH = (
    Milestone.SEND,
    Milestone.REVIEW,
    Milestone.OFFER,
    Milestone.DOCUMENTS,
    Milestone.SIGN,
    Milestone.DISBURSE,
)
CURRENT: dict[ApplicationStatus, Milestone] = {
    S.DRAFT: Milestone.SEND,
    S.NEEDS_INFO: Milestone.ANSWER,
    **{
        status: Milestone.REVIEW
        for status in (
            S.SUBMITTED,
            S.VALIDATION,
            S.ENRICHMENT,
            S.WAITING_EXTERNAL,
            S.SCORING,
            S.DECISION,
            S.MANUAL_REVIEW,
        )
    },
    S.PRE_APPROVED: Milestone.OFFER,
    S.PRE_APPROVED_WITH_CHANGES: Milestone.OFFER,
    S.OFFER_ACCEPTED: Milestone.DOCUMENTS,
    S.DOCUMENTS_READY: Milestone.SIGN,
    S.SIGNED: Milestone.DISBURSE,
}


def remaining(status: ApplicationStatus) -> list[Milestone]:
    """Текущий шаг и все следующие; у закрытой заявки — пусто."""
    current = CURRENT.get(status)
    if current is None:
        return []
    if current == Milestone.ANSWER:
        return [Milestone.ANSWER, *PATH[PATH.index(Milestone.REVIEW) :]]
    return list(PATH[PATH.index(current) :])
