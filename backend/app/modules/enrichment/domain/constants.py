from enum import StrEnum


class ExternalSource(StrEnum):
    """Внешние источники сведений о заёмщике. В прототипе все — локальные симуляторы."""

    REGISTRY = "registry"  # ЕГРЮЛ (для ООО) и ЕГРИП (для ИП): существование, статус, ОКВЭД
    TRANSPARENT_BUSINESS = "transparent_business"  # ФНС «Прозрачный бизнес»: налоги, долги, адреса
    CREDIT_BUREAU = "credit_bureau"  # бюро кредитных историй: обязательства и просрочки


SOURCE_TITLES = {
    ExternalSource.REGISTRY: "ЕГРЮЛ / ЕГРИП",
    ExternalSource.TRANSPARENT_BUSINESS: "ФНС «Прозрачный бизнес»",
    ExternalSource.CREDIT_BUREAU: "Бюро кредитных историй",
}

# Без этих источников решение не принимается: заявка ждёт повтора, а потом уходит менеджеру.
# Без «Прозрачного бизнеса» оценка идёт дальше с пометкой о неполных данных
REQUIRED_SOURCES = frozenset({ExternalSource.REGISTRY, ExternalSource.CREDIT_BUREAU})


class SourceStatus(StrEnum):
    OK = "ok"
    NOT_FOUND = "not_found"  # источник ответил: сведений нет (тоже результат проверки)
    UNAVAILABLE = "unavailable"  # не ответил за таймаут или вернул ошибку после повторов
    INVALID_RESPONSE = "invalid_response"  # ответ не по контракту
