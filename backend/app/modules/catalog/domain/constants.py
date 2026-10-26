from enum import StrEnum


class ProductType(StrEnum):
    OVERDRAFT = "overdraft"
    EXPRESS_LOAN = "express_loan"
    WORKING_CAPITAL = "working_capital"
    INVESTMENT = "investment"
    BUSINESS_CARD = "business_card"
    LEASING = "leasing"
    GOVERNMENT_PROGRAM = "government_program"


class CreditPurpose(StrEnum):
    CASH_GAP = "cash_gap"  # кассовый разрыв
    WORKING_CAPITAL = "working_capital"  # пополнение оборотных средств
    EQUIPMENT = "equipment"  # покупка оборудования / транспорта
    REAL_ESTATE = "real_estate"  # коммерческая недвижимость
    EXPANSION = "expansion"  # развитие, открытие точки
    TENDER = "tender"  # исполнение госконтракта
    REFINANCING = "refinancing"
    OTHER = "other"


PURPOSE_TITLES = {
    CreditPurpose.CASH_GAP: "кассовый разрыв",
    CreditPurpose.WORKING_CAPITAL: "пополнение оборотных средств",
    CreditPurpose.EQUIPMENT: "оборудование или транспорт",
    CreditPurpose.REAL_ESTATE: "коммерческая недвижимость",
    CreditPurpose.EXPANSION: "развитие бизнеса, новая точка",
    CreditPurpose.TENDER: "исполнение госконтракта",
    CreditPurpose.REFINANCING: "рефинансирование долга",
    CreditPurpose.OTHER: "другая цель",
}
