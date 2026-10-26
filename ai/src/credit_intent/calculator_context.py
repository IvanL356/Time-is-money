"""Read frontendV1's explicit calculator message as a user's hypothetical scenario.

This is not general credit intake and never supplies authoritative bank terms.
"""

import re

from .strategies import CalculatorChoice

CALCULATOR = re.compile(
    r"^Рассчитал кредит:\s*(?P<amount>[\d ]+)\s*(?:₽|руб\.?)\s+на\s+"
    r"(?P<term>\d+)\s*(?P<unit>месяц\w*|мес\.?|лет|год\w*)\s+под\s+"
    r"(?P<rate>\d+(?:[.,]\d+)?)\s*%\s*,\s*плат[её]ж\s+"
    r"(?P<payment>[\d ]+)\s*(?:₽|руб\.?)\s*(?:[.!?]|$)",
    re.IGNORECASE,
)


def from_messages(messages: list[dict]) -> CalculatorChoice | None:
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        text = message["content"].replace("\u00a0", " ").replace("\u202f", " ")
        match = CALCULATOR.match(text)
        if not match:
            continue
        values = match.groupdict()
        months = int(values["term"]) * (
            12 if values["unit"].lower().startswith(("год", "лет")) else 1
        )
        try:
            return CalculatorChoice(
                amount=int(values["amount"].replace(" ", "")),
                term_months=months,
                rate=float(values["rate"].replace(",", ".")),
                monthly_payment=int(values["payment"].replace(" ", "")),
            )
        except ValueError:
            return None
    return None
