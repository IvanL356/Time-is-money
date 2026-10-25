INTENT_LABELS = (
    "working_capital",
    "investment",
    "overdraft",
    "refinance",
    "consultation",
)

LABEL_TITLES = {
    "working_capital": "Оборотный кредит",
    "investment": "Инвестиционный кредит",
    "overdraft": "Овердрафт",
    "refinance": "Рефинансирование",
    "consultation": "Консультация / подбор",
}

LABEL_TO_PRODUCT_HINT = {
    "working_capital": "оборотный кредит / кредит на пополнение оборотных средств",
    "investment": "инвестиционный кредит / кредит на основные средства",
    "overdraft": "овердрафт к расчётному счёту",
    "refinance": "рефинансирование действующего кредита",
    "consultation": "нужен диалог: уточнить цель и подобрать продукт",
}

ID2LABEL = {i: label for i, label in enumerate(INTENT_LABELS)}
LABEL2ID = {label: i for i, label in enumerate(INTENT_LABELS)}
