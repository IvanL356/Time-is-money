from enum import StrEnum


class DocumentKind(StrEnum):
    # Загружает клиент — по запросу банка или вместе с заявкой
    FINANCIAL_STATEMENT = "financial_statement"  # бухгалтерская отчётность
    BANK_STATEMENT = "bank_statement"  # выписка по счёту в другом банке
    COLLATERAL = "collateral"  # документы по залогу
    OTHER = "other"
    # Формирует банк после принятия предложения (в прототипе — заглушки)
    LOAN_AGREEMENT = "loan_agreement"  # кредитный договор
    PAYMENT_SCHEDULE = "payment_schedule"  # график платежей


class DocumentOrigin(StrEnum):
    CLIENT = "client"
    BANK = "bank"


# Документы в БД, а не в файловом хранилище: в прототипе они маленькие (заглушки и синтетика)
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024

# Что клиент может загрузить сам; договор и график формирует банк
CLIENT_KINDS = frozenset(
    {
        DocumentKind.FINANCIAL_STATEMENT,
        DocumentKind.BANK_STATEMENT,
        DocumentKind.COLLATERAL,
        DocumentKind.OTHER,
    }
)
KIND_TITLES = {
    DocumentKind.FINANCIAL_STATEMENT: "Бухгалтерская отчётность",
    DocumentKind.BANK_STATEMENT: "Выписка по счёту",
    DocumentKind.COLLATERAL: "Документы по залогу",
    DocumentKind.OTHER: "Другой документ",
    DocumentKind.LOAN_AGREEMENT: "Кредитный договор",
    DocumentKind.PAYMENT_SCHEDULE: "График платежей",
}
ALLOWED_CONTENT_TYPES = frozenset(
    {
        "application/pdf",
        "text/plain",
        "text/csv",
        "image/png",
        "image/jpeg",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
)


# Что формирует банк и подписывает клиент — после принятия предложения
BANK_KINDS = frozenset({DocumentKind.LOAN_AGREEMENT, DocumentKind.PAYMENT_SCHEDULE})
