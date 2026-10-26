from enum import StrEnum


class ApplicationStatus(StrEnum):
    """Статус кредитной заявки. Переходы между статусами — domain/state_machine.py."""

    DRAFT = "draft"  # черновик: клиент заполняет, банк заявку не видит
    SUBMITTED = "submitted"  # отправлена, ждёт обработки
    VALIDATION = "validation"  # проверка полноты и корректности
    NEEDS_INFO = "needs_info"  # банк просит дополнить данные
    ENRICHMENT = "enrichment"  # сведения из ЕГРЮЛ/ЕГРИП, «Прозрачного бизнеса», БКИ
    WAITING_EXTERNAL = "waiting_external"  # источник не ответил — автоматический повтор
    SCORING = "scoring"  # оценка риска
    DECISION = "decision"  # кредитная логика выбирает исход
    MANUAL_REVIEW = "manual_review"  # решает менеджер банка
    PRE_APPROVED = "pre_approved"  # предодобрена на запрошенных условиях
    PRE_APPROVED_WITH_CHANGES = "pre_approved_with_changes"  # встречное предложение
    REJECTED = "rejected"
    OFFER_ACCEPTED = "offer_accepted"  # клиент принял условия
    DOCUMENTS_READY = "documents_ready"  # договор и график сформированы
    SIGNED = "signed"  # подписано (имитация)
    DISBURSED = "disbursed"  # деньги выданы (имитация)
    CANCELLED = "cancelled"  # отменена клиентом
    EXPIRED = "expired"  # не выполнено нужное действие в срок


# Итоговые статусы: из них переходов нет, заявка закрыта
FINAL_STATUSES = frozenset(
    {
        ApplicationStatus.REJECTED,
        ApplicationStatus.DISBURSED,
        ApplicationStatus.CANCELLED,
        ApplicationStatus.EXPIRED,
    }
)


class Actor(StrEnum):
    """Кто выполняет переход. Права внутри роли (кто из сотрудников клиента может отправить
    заявку) проверяет сервис по членству в компании, машина состояний — только тип участника."""

    CLIENT = "client"  # представитель компании в кабинете
    BANK = "bank"  # менеджер или кредитный аналитик
    SYSTEM = "system"  # автоматический конвейер банка


class Action(StrEnum):
    """Действие над заявкой. Код пишется в историю и аудит, поэтому значения не переименовываем."""

    CREATE = "create"  # появление черновика — только в истории, это не переход
    SUBMIT = "submit"
    START_VALIDATION = "start_validation"
    REQUEST_INFO = "request_info"
    RESUBMIT = "resubmit"
    PASS_VALIDATION = "pass_validation"
    WAIT_FOR_SOURCES = "wait_for_sources"
    RETRY_ENRICHMENT = "retry_enrichment"
    COMPLETE_ENRICHMENT = "complete_enrichment"
    COMPLETE_SCORING = "complete_scoring"
    ESCALATE = "escalate"
    APPROVE = "approve"
    APPROVE_WITH_CHANGES = "approve_with_changes"
    REJECT = "reject"
    ACCEPT_OFFER = "accept_offer"
    PREPARE_DOCUMENTS = "prepare_documents"
    SIGN = "sign"
    DISBURSE = "disburse"
    CANCEL = "cancel"
    EXPIRE = "expire"


ACTION_TITLES: dict[Action, str] = {
    Action.CREATE: "Создать заявку",
    Action.SUBMIT: "Отправить заявку",
    Action.START_VALIDATION: "Начать проверку",
    Action.REQUEST_INFO: "Запросить уточнения",
    Action.RESUBMIT: "Отправить дополненную заявку",
    Action.PASS_VALIDATION: "Завершить проверку данных",
    Action.WAIT_FOR_SOURCES: "Ждать ответа внешних источников",
    Action.RETRY_ENRICHMENT: "Повторить запрос к источникам",
    Action.COMPLETE_ENRICHMENT: "Завершить сбор сведений",
    Action.COMPLETE_SCORING: "Завершить оценку риска",
    Action.ESCALATE: "Передать менеджеру",
    Action.APPROVE: "Одобрить",
    Action.APPROVE_WITH_CHANGES: "Одобрить на других условиях",
    Action.REJECT: "Отказать",
    Action.ACCEPT_OFFER: "Принять предложение",
    Action.PREPARE_DOCUMENTS: "Сформировать документы",
    Action.SIGN: "Подписать документы",
    Action.DISBURSE: "Выдать кредит",
    Action.CANCEL: "Отменить заявку",
    Action.EXPIRE: "Закрыть по истечении срока",
}

ACTOR_TITLES: dict[Actor, str] = {
    Actor.CLIENT: "клиент",
    Actor.BANK: "банк",
    Actor.SYSTEM: "система",
}


class Stage(StrEnum):
    """Крупный шаг пути клиента — для полосы прогресса в кабинете."""

    APPLICATION = "application"  # заявка
    REVIEW = "review"  # проверка
    DECISION = "decision"  # решение
    PAPERWORK = "paperwork"  # оформление
    FINISHED = "finished"  # итог


STAGE_TITLES: dict[Stage, str] = {
    Stage.APPLICATION: "Заявка",
    Stage.REVIEW: "Проверка",
    Stage.DECISION: "Решение",
    Stage.PAPERWORK: "Оформление",
    Stage.FINISHED: "Итог",
}


class Party(StrEnum):
    """Чьего действия ждёт заявка: подсказка клиенту «от кого сейчас зависит»."""

    CLIENT = "client"
    BANK = "bank"
    SYSTEM = "system"
    NOBODY = "nobody"  # заявка закрыта


class JobKind(StrEnum):
    """Задача конвейера для воркера. process — выполнить следующий шаг по текущему статусу."""

    PROCESS = "process"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
