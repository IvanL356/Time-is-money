"""Pull application fields out of one utterance. Empty means the agent should ask."""

from __future__ import annotations

import re

SLOT_NAMES = (
    "amount",
    "term_months",
    "monthly_revenue",
    "business_age_months",
    "collateral",
    "industry",
)

INDUSTRIES = (
    ("кофейн", "кофейня"),
    ("пекарн", "пекарня"),
    ("салон", "салон красоты"),
    ("барбер", "барбершоп"),
    ("стоматолог", "стоматология"),
    ("автосервис", "автосервис"),
    ("цветоч", "цветочный магазин"),
    ("маникюр", "студия маникюра"),
    ("аптек", "аптека"),
    ("фитнес", "фитнес"),
    ("клиник", "клиника"),
    ("шаурм", "общепит"),
    ("общепит", "общепит"),
    ("horeca", "общепит"),
    ("хорека", "общепит"),
    ("wildberries", "маркетплейс"),
    ("озон", "маркетплейс"),
    ("ozon", "маркетплейс"),
    ("магазин", "магазин"),
)

MONEY_RE = re.compile(
    r"(?P<special>полтора|пол)\s+миллион\w*"
    r"|(?P<grouped>\d+(?:[ \u00a0]\d{3})+)"
    r"|(?P<num>\d+(?:[.,]\d+)?)\s*(?P<unit>млн|миллион\w*|тыс\w*|к)\b"
    r"|(?P<bare>\d{5,9})\b",
    re.IGNORECASE,
)
TERM_RE = re.compile(
    r"на\s+полгода|полгода"
    r"|на\s+год\b"
    r"|(?P<n>\d+)\s*(?P<u>месяц\w*|мес\b|год\w*|лет\w*)",
    re.IGNORECASE,
)
# Age patterns stay adjacent to their subject, so "ООО, нужен кредит на год"
# cannot turn the requested loan term into business age.
DURATION = r"(?:(?P<n>\d+)\s*(?P<u>месяц\w*|мес\b|год\w*|лет\b)|(?P<half>полгода))"
FORWARD_AGE_RE = re.compile(
    r"\b(?:ип|ооо|ао|бизнес\w*|компани\w*|работаем|существуем|открыт\w*)"
    r"\s*(?:(?:работает|работаем|существует|существуем|открыт\w*|уже|около|более|почти)\s*){0,3}"
    + DURATION,
    re.IGNORECASE,
)
REVERSE_AGE_RE = re.compile(
    DURATION
    + r"\s*(?:уже\s*)?(?:в\s+бизнесе|работаем|работы\b|существует\s+(?:бизнес|компания))",
    re.IGNORECASE,
)

REVENUE_RE = re.compile(r"\b(?:выручк\w*|оборот(?:а|ом|у)?|касса)\b")
AMOUNT_RE = re.compile(
    r"\b(?:кредит(?:а|у|ом)?|займ(?:а)?|заем(?:а)?|нужен|нужно|нужны|"
    r"запрашиваем|требуется|просим|сумма|деньги)\b"
)
MONTHLY_RE = re.compile(r"^\s*(?:руб\w*\.?\s*)?(?:в месяц|/мес)\b")


def extract_slots(text: str) -> dict:
    raw = text or ""
    norm = raw.lower().replace("ё", "е")
    slots = {
        "amount": _money(norm, role="amount"),
        "term_months": _term(norm),
        "monthly_revenue": _money(norm, role="revenue"),
        "business_age_months": _age(norm),
        "collateral": _collateral(norm),
        "industry": _industry(norm),
    }
    annual = _money(norm, role="annual")
    if annual is not None:
        slots["annual_revenue"] = annual
    missing = [name for name in SLOT_NAMES if slots[name] is None]
    if annual is not None and "monthly_revenue" in missing:
        missing.remove("monthly_revenue")
    return {"slots": slots, "missing_slots": missing}


def _money(text: str, role: str) -> int | None:
    found: list[tuple[int, str]] = []
    for match in MONEY_RE.finditer(text):
        window = text[max(0, match.start() - 40) : match.start()]
        revenue = list(REVENUE_RE.finditer(window))
        amount = list(AMOUNT_RE.finditer(window))
        # Use the latest explicit subject: "оборотный кредит" is not revenue,
        # and "выручка 3 млн, нужен кредит 1 млн" contains two different values.
        is_revenue = bool(revenue) and (
            not amount or revenue[-1].start() > amount[-1].start()
        )
        suffix = text[match.end() : match.end() + 30]
        if MONTHLY_RE.match(suffix):
            is_revenue = True
        is_annual = is_revenue and (
            re.search(r"\b(?:годов\w*|за год|в год)\b", window)
            or re.match(r"^\s*(?:руб\w*\.?\s*)?(?:в год|за год|/год)\b", suffix)
        )
        if role == "annual" and not is_annual:
            continue
        if role == "revenue" and (not is_revenue or is_annual):
            continue
        if role == "amount" and is_revenue:
            continue
        found.append((_value(match), window))
    if not found:
        return None
    return found[0][0]


def _value(match: re.Match) -> int:
    if match.group("special"):
        return 1_500_000 if match.group("special") == "полтора" else 500_000
    if match.group("grouped"):
        return int(match.group("grouped").replace(" ", "").replace("\u00a0", ""))
    if match.group("bare"):
        return int(match.group("bare"))
    number = float(match.group("num").replace(",", "."))
    unit = match.group("unit").lower()
    if unit.startswith(("млн", "миллион")):
        return int(number * 1_000_000)
    if unit == "к" or unit.startswith("тыс"):
        return int(number * 1_000)
    return int(number)


def _duration_months(match: re.Match) -> int:
    if match.groupdict().get("half"):
        return 6
    number = int(match.group("n"))
    return number if match.group("u").lower().startswith("мес") else number * 12


def _age_matches(text: str) -> list[re.Match]:
    return list(FORWARD_AGE_RE.finditer(text)) + list(REVERSE_AGE_RE.finditer(text))


def _term(text: str) -> int | None:
    ages = _age_matches(text)
    for match in TERM_RE.finditer(text):
        if any(age.start() <= match.start() < age.end() for age in ages):
            continue
        prefix = text[: match.start()]
        suffix = text[match.end() :]
        # Reporting periods and calendar dates describe the business, not the loan.
        if re.search(
            r"\b(?:за|в|с|от|до)(?:\s+(?:последни\w*|прошлы\w*|предыдущи\w*))?\s*$",
            prefix,
        ):
            continue
        clause = re.split(r"[,;.!?]", prefix)[-1]
        reporting = list(REVENUE_RE.finditer(clause))
        loan = list(AMOUNT_RE.finditer(clause))
        if (
            reporting
            and (not loan or reporting[-1].start() > loan[-1].start())
            and not re.search(r"\b(?:на|срок(?:ом)?|период)\s*$", prefix)
        ):
            continue
        if re.match(r"\s*назад\b", suffix):
            continue
        number = match.group("n")
        if number is not None and int(number) >= 1900:
            continue
        chunk = match.group(0)
        if "полгода" in chunk:
            return 6
        if number is None:
            return 12
        unit = match.group("u").lower()
        return int(number) if unit.startswith("мес") else int(number) * 12
    return None


def _age(text: str) -> int | None:
    matches = _age_matches(text)
    if not matches:
        return None
    return _duration_months(min(matches, key=lambda match: match.start()))


def extract_profile_slots(text: str) -> dict:
    """Optional explicit profile facts; absent values never become required slots."""
    norm = (text or "").lower().replace("ё", "е")
    profile = {}
    rating = re.search(
        r"\b(?:кредитн\w*\s+)?рейтинг(?:а|ом)?\s*(?:[:=—-]\s*)?([abcdабвсд])\b", norm
    )
    if rating and not re.search(r"\b(?:нет|не|без)\s*$", norm[: rating.start()]):
        profile["credit_rating"] = (
            rating.group(1)
            .upper()
            .translate(
                str.maketrans({"А": "A", "Б": "B", "В": "B", "С": "C", "Д": "D"})
            )
        )
    forms = set()
    for pattern, value in (
        (r"\b(?:ип|индивидуальн\w*\s+предпринимател\w*)\b", "ip"),
        (r"\b(?:ооо|общество\s+с\s+ограниченной\s+ответственностью)\b", "ooo"),
        (r"\b(?:ао|пао|акционерн\w*\s+общество)\b", "ao"),
    ):
        for match in re.finditer(pattern, norm):
            if not re.search(r"\b(?:не|не являюсь|нет)\s*$", norm[: match.start()]):
                forms.add(value)
    if len(forms) == 1:
        profile["legal_form"] = forms.pop()
    return profile


def _collateral(text: str) -> str | None:
    if re.search(r"без залога|залога нет|не предлага\w* залог", text):
        return "none"
    if re.search(r"\bзалог", text):
        return "yes"
    return None


def _industry(text: str) -> str | None:
    for needle, label in INDUSTRIES:
        if needle in text:
            return label
    return None
