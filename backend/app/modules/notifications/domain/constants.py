from enum import StrEnum


class NotificationKind(StrEnum):
    """Внутренние уведомления — только в кабинете: без email, SMS и мессенджеров (условие кейса)."""

    STATUS_CHANGED = "status_changed"  # заявка перешла в новый статус
    ACTION_REQUIRED = "action_required"  # нужно действие клиента: уточнения, оффер, подпись
    REVIEW_QUEUE = "review_queue"  # сотруднику банка: новая заявка в очереди ручной проверки
