from app.core.errors import ExternalServiceError


class MLUnavailable(ExternalServiceError):
    code = "ml_unavailable"
    detail = "ИИ-модель не ответила, попробуйте позже"


class MLBadResponse(ExternalServiceError):
    code = "ml_bad_response"
    detail = "ИИ-модель вернула ответ в неожиданном формате"
