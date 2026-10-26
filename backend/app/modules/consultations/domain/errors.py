from app.core.errors import AppError, Conflict, NotFound, PermissionDenied


class GuestSessionDisabled(PermissionDenied):
    code = "guest_session_disabled"
    detail = "Гостевой режим выключен — войдите в кабинет"


class ConsultationNotFound(NotFound):
    """И для несуществующей, и для чужой консультации."""

    code = "consultation_not_found"
    detail = "Консультация не найдена"


class ConsultationCompanyRequired(AppError):
    code = "consultation_company_required"
    detail = "Стратегию можно выбрать только в консультации о компании: совет строится по её показателям"


class LoanParamsIncomplete(Conflict):
    code = "loan_params_incomplete"
    detail = "Ассистент ещё не понял сумму, срок и цель кредита — напишите их в чате"
