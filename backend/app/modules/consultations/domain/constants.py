from enum import StrEnum

from app.modules.catalog.domain.constants import CreditPurpose
from app.modules.companies.domain.constants import Strategy


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class DialogueStage(StrEnum):
    """Где диалог: собираем сведения, сведения собраны (можно подбирать) или дан совет по стратегии."""

    COLLECTING = "collecting"
    READY = "ready"
    STRATEGY = "strategy"


DEFAULT_TITLE = "Консультация"

# Сколько продуктов подбора показывать в ответе ассистента — карточки «Детали подбора».
# Ассистент в тексте называет до трёх самых дешёвых продуктов каталога, а карточки идут по рейтингу:
# с запасом в пять названные в тексте продукты не пропадают из карточек
CHAT_RECOMMENDATIONS_LIMIT = 5

# Нажатие кнопки стратегии попадает в историю консультации сообщением пользователя
STRATEGY_MESSAGE = "Выбираю стратегию «{title}»"

# Подписи целей кредита для интерфейса (фронтенд показывает purpose как есть)
PURPOSE_LABELS = {
    CreditPurpose.CASH_GAP: "Кассовый разрыв",
    CreditPurpose.WORKING_CAPITAL: "Пополнение оборотных средств",
    CreditPurpose.EQUIPMENT: "Оборудование и транспорт",
    CreditPurpose.REAL_ESTATE: "Коммерческая недвижимость",
    CreditPurpose.EXPANSION: "Развитие бизнеса",
    CreditPurpose.TENDER: "Исполнение госконтракта",
    CreditPurpose.REFINANCING: "Рефинансирование",
    CreditPurpose.OTHER: "Другое",
}

# Чего не хватает для подбора: коды полей ИИ-ассистента → подписи списка «Уточнить»
FIELD_LABELS = {
    "goal": "цель кредита",
    "amount": "сумма кредита",
    "term_months": "срок кредита",
    "legal_form": "форма бизнеса: ИП, ООО или АО",
    "industry": "вид деятельности",
    "revenue": "выручка в месяц или за год",
    "business_age_months": "сколько работает бизнес",
    "collateral": "есть ли залог",
}

# Что советует заглушка по каждой стратегии — по описаниям карточек из макета аналитика
STRATEGY_ADVICE = {
    Strategy.PROFITABILITY: (
        "стабилизировать денежный поток и сократить издержки, не перегружая бизнес долгом. "
        "Начните с закупок, аренды и убыточных позиций. Новый кредит — только чтобы закрыть "
        "кассовый разрыв или рефинансировать дорогой долг."
    ),
    Strategy.GROWTH: (
        "вкладываться в масштабирование: новые точки, оборудование, расширение ассортимента. "
        "Под это подходят инвестиционный и льготный кредит, а для техники — кредит на оборудование."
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
