from app.core.errors import NotFound


class NotificationNotFound(NotFound):
    code = "notification_not_found"
    detail = "Уведомление не найдено"
