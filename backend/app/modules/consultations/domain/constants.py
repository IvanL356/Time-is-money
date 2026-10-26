from enum import StrEnum

from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.companies.domain.constants import Strategy


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


DEFAULT_TITLE = "Консультация"

# Нажатие кнопки стратегии попадает в историю консультации сообщением пользователя
STRATEGY_MESSAGE = "Выбираю стратегию «{title}»"

# Что советует заглушка по каждой стратегии — по описаниям карточек из макета аналитика
STRATEGY_ADVICE = {
    Strategy.PROFITABILITY: (
        "стабилизировать денежный поток и сократить издержки, не перегружая бизнес долгом. "
        "Начните с закупок, аренды и убыточных позиций. Новый кредит — только чтобы закрыть "
        "кассовый разрыв или рефинансировать дорогой долг."
    ),
    Strategy.GROWTH: (
        "вкладываться в масштабирование: новые точки, оборудование, расширение ассортимента. "
        "Под это подходят инвестиционный кредит и лизинг."
    ),
    Strategy.BALANCE: (
        "сгладить кассовые разрывы и сезонность: откладывать резерв в сильные месяцы, договориться "
        "с поставщиками об отсрочке, держать овердрафт на случай разрыва."
    ),
}

PURPOSE_KEYWORDS: dict[CreditPurpose, tuple[str, ...]] = {
    CreditPurpose.CASH_GAP: ("кассов", "разрыв", "овердрафт"),
    CreditPurpose.EQUIPMENT: ("оборудован", "станок", "техник", "транспорт", "машин", "лизинг"),
    CreditPurpose.REAL_ESTATE: ("недвижим", "помещени", "склад", "офис", "здани"),
    CreditPurpose.TENDER: ("госконтракт", "тендер", "госзаказ", "44-фз", "223-фз"),
    CreditPurpose.REFINANCING: ("рефинанс", "перекредит"),
    CreditPurpose.EXPANSION: ("развити", "открыт", "расширен", "филиал", "точк"),
    CreditPurpose.WORKING_CAPITAL: ("оборот", "закупк", "товар", "сырь", "зарплат"),
}
