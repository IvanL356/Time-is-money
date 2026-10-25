from app.core.errors import AppError, NotFound


class ConsultationNotFound(NotFound):
    """И для несуществующего чата, и для чата другой гостевой сессии."""

    code = "chat_not_found"
    detail = "Диалог не найден"


class ConsultationCompanyRequired(AppError):
    code = "chat_company_required"
    detail = "Стратегию можно выбрать только в диалоге о компании: совет строится по её показателям"
