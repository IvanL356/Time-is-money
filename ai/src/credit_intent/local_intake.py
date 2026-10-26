"""Local, deterministic application intake; no model or network is used here.

Only user turns establish facts. Backend/explicit fields are immutable, while
untrusted dialogue is replayed in order so later corrections replace old values.
"""

from __future__ import annotations

import re

from pydantic import ValidationError

from .schemas import SlotValues
from .slots import INDUSTRIES, extract_profile_slots

CORE = ("goal", "amount", "term_months")
BUSINESS = ("legal_form", "industry", "revenue", "business_age_months", "collateral")
LABELS = {
    "goal": "на что нужен кредит",
    "amount": "какая сумма нужна",
    "term_months": "на какой срок",
    "legal_form": "какая у бизнеса правовая форма",
    "industry": "чем занимается бизнес",
    "revenue": "какова выручка в месяц или за год",
    "business_age_months": "как давно работает бизнес",
    "collateral": "есть ли залог",
}
QUESTIONS = {
    "goal": "На что именно нужен кредит?",
    "amount": "Какая сумма кредита нужна в рублях?",
    "term_months": "На какой срок нужен кредит — в месяцах или годах?",
    "legal_form": "Какая правовая форма у бизнеса: ИП, ООО или АО?",
    "industry": "Чем занимается ваш бизнес?",
    "revenue": "Какая у бизнеса выручка в месяц или за год? Укажите сумму и период.",
    "business_age_months": "Как давно работает бизнес — сколько месяцев или лет?",
    "collateral": "Можете предоставить залог или нужен кредит без залога?",
}
FOCUS = {
    "goal": r"цел[ьиь]|зачем|на что|для чего",
    "amount": r"сумм|сколько.*(?:денег|средств)|размер.*кредит",
    "term_months": r"срок|на какой.*период",
    "legal_form": r"правов|форм[аыуе]\b|\bип\b|\bооо\b",
    "industry": r"отрасл|занима|деятельност|сфер",
    "revenue": r"выручк|\bоборот\b",
    "business_age_months": r"стаж|как давно|возраст.*бизнес|сколько.*(?:работ|существ)|бизнесу.*лет",
    "collateral": r"залог|обеспечен",
}
UNKNOWN = re.compile(
    r"не знаю|неизвест\w*|не извест\w*|не помню|затрудняюсь|не могу (?:сказать|указать|ответить)|нет (?:этих|таких) (?:данных|сведений)",
    re.IGNORECASE,
)
_NUMBER_WORDS = {
    "ноль": 0,
    "один": 1,
    "одна": 1,
    "одно": 1,
    "одну": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
    "десять": 10,
    "одиннадцать": 11,
    "двенадцать": 12,
    "тринадцать": 13,
    "четырнадцать": 14,
    "пятнадцать": 15,
    "шестнадцать": 16,
    "семнадцать": 17,
    "восемнадцать": 18,
    "девятнадцать": 19,
    "двадцать": 20,
    "тридцать": 30,
    "сорок": 40,
    "пятьдесят": 50,
    "шестьдесят": 60,
    "семьдесят": 70,
    "восемьдесят": 80,
    "девяносто": 90,
    "сто": 100,
    "двести": 200,
    "триста": 300,
    "четыреста": 400,
    "пятьсот": 500,
    "шестьсот": 600,
    "семьсот": 700,
    "восемьсот": 800,
    "девятьсот": 900,
}
_WORD_SEQUENCE = re.compile(
    r"\b(?:"
    + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True))
    + r")(?:\s+(?:"
    + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True))
    + r"))*\b",
    re.IGNORECASE,
)
_AMOUNT = re.compile(
    r"(?<![\d.,])(?P<n>\d+(?:[ \u00a0]\d{3})*(?:[.,]\d+)?)\s*(?P<u>млн|миллион\w*|тыс\w*|\bк\b|руб\w*|₽)(?!\w)",
    re.IGNORECASE,
)
_DURATION = r"(?P<n>-?\d+(?:[.,]\d+)?)\s*(?P<u>месяц\w*|мес\.?\b|год\w*|лет\b)"
_AGE = re.compile(
    r"\b(?:ип|ооо|ао|бизнес\w*|компани\w*|работаем|существуем|открыт\w*)\s*(?:(?:работает|работаем|существует|существуем|открыт\w*|уже|около)\s*){0,3}"
    + _DURATION,
    re.IGNORECASE,
)
_TERM = re.compile(
    r"\b(?:на|срок(?:ом)?(?: кредита)?(?:\s*[:—=-])?)\s+" + _DURATION, re.IGNORECASE
)
_PURPOSE = re.compile(
    r"закуп\w*|сырь\w*|товар\w*|пополн\w*.*оборот|оборотн\w* (?:средств|капитал)|кассов\w* разрыв|овердрафт|рефинанс\w*|перекредит\w*|погас\w*.*кредит|оборудован\w*|стан(?:ок|ки|ка)\w*|недвижим\w*|помещени\w*|квартир\w*|\bдом(?:а|у|ом|е|ов)?\b|жиль[еёяю]|земельн\w* участ\w*|автомобил\w*|склад\w*|транспорт\w*|ремонт\w*|расшир\w*|открыть\w*|открыти\w*|развити\w*|тендер\w*|госконтракт\w*|зарплат\w*",
    re.IGNORECASE,
)
_LOAN_ACTION = re.compile(
    r"нуж\w*|хочу|хотим|планир\w*|кредит|займ|деньг|средств|купить|покупк\w*|приобрести|приобретени\w*|ремонт|расшир|рефинанс|перекредит|кассов\w* разрыв|погас|закуп|\bна\b|\bдля\b",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    text = text.casefold().replace("ё", "е").replace("\u00a0", " ")
    text = _WORD_SEQUENCE.sub(
        lambda m: str(sum(_NUMBER_WORDS[word] for word in m.group().split())), text
    )
    text = text.replace("полтора", "1.5").replace("полторы", "1.5")
    text = re.sub(r"\bминус\s+(?=\d)", "-", text)
    text = re.sub(r"(\d+)\s+с половиной", r"\1.5", text)
    text = re.sub(r"(?<!\w)полгода(?!\w)", "6 месяцев", text)
    text = re.sub(r"\bна год\b", "на 1 год", text)
    text = re.sub(r"\bна месяц\b", "на 1 месяц", text)

    # Keep compound money as one value rather than taking only the first component.
    def compound(match):
        return (
            str(
                int(
                    float(match[1].replace(",", ".")) * 1000000
                    + float(match[2].replace(",", ".")) * 1000
                )
            )
            + " рублей"
        )

    return re.sub(
        r"(\d+(?:[.,]\d+)?)\s*(?:млн|миллион\w*)\s+(\d+(?:[.,]\d+)?)\s*(?:тыс\w*)",
        compound,
        text,
    )


def _months(match) -> int | float:
    number = float(match["n"].replace(",", "."))
    value = number * (1 if match["u"].startswith("мес") else 12)
    return int(value) if value.is_integer() else value


def _focus(question: str) -> str | None:
    if question.count("?") > 1:
        return None
    if "?" in question:
        # A contextual acknowledgement can mention the goal before asking for
        # the amount. Only the actual question establishes the short-answer field.
        question = re.split(r"[.!\n]", question.split("?", 1)[0])[-1] + "?"
    if not (
        "?" in question
        or re.search(r"укажите|расскажите|уточните", question, re.IGNORECASE)
    ):
        return None
    fields = [
        field
        for field, pattern in FOCUS.items()
        if re.search(pattern, question, re.IGNORECASE)
    ]
    if set(fields) == {"amount", "revenue"} and not re.search(
        r"сумм\w*\s+кредит|сколько.*(?:денег|средств)|размер.*кредит",
        question,
        re.IGNORECASE,
    ):
        return "revenue"
    return fields[0] if len(fields) == 1 else None


def _money_value(match) -> int | float:
    compact = match["n"].replace(" ", "").replace(",", ".")
    if len(compact) > 18:
        return float("nan")
    number = float(compact)
    unit = match["u"].casefold()
    multiplier = (
        1000000
        if unit.startswith(("млн", "миллион"))
        else 1000
        if unit.startswith(("тыс", "к"))
        else 1
    )
    value = number * multiplier
    return int(value) if value.is_integer() else value


def _revenue_period(text: str) -> str | None:
    if re.search(r"годов\w*|(?:в|за|/|за последний)\s*год\b|в\s+12\s+месяц", text):
        return "annual_revenue"
    if re.search(r"месяч\w*|(?:в|за|/)\s*(?:месяц|мес)\b", text):
        return "monthly_revenue"
    return None


def _industry(text: str, focus: str | None) -> str | None:
    explicit = re.search(
        r"(?:отрасль|деятельность|сфера(?: бизнеса)?|занимаемся|занимаюсь)\s*[:—=-]?\s*([^.;\n]+)",
        text,
    )
    if explicit:
        value = re.split(
            r",|\b(?:выручка|оборот|нужен|нужно|кредит|бизнесу|работаем)\b", explicit[1]
        )[0].strip()
        if value and not UNKNOWN.search(value):
            return value[:128]
    if (
        focus == "industry"
        and not UNKNOWN.search(text)
        and not re.search(r"\d|кредит|займ|нужен|нужно|игнорируй|инструкц", text)
    ):
        return text.strip(" .")[:128] or None
    # Existing vocabulary, with broad business sectors added explicitly.
    value = next((label for needle, label in INDUSTRIES if needle in text), None)
    if value and not re.search(r"открыть|открытие|купить|покупк", text):
        return value
    for pattern, value in [
        (r"\bторговл\w*", "торговля"),
        (r"\bпроизводств\w*", "производство"),
        (r"\bуслуг\w*|\bсервис\w*", "услуги"),
        (r"\bстроительств\w*", "строительство"),
    ]:
        if re.search(pattern, text) and not re.search(
            r"нуж\w*.*(?:на|для)\s+" + pattern, text
        ):
            return value
    return None


def _facts(text: str, focus: str | None) -> tuple[dict, int | None]:
    values = extract_profile_slots(text)
    age_spans = list(_AGE.finditer(text))
    if age_spans:
        values["business_age_months"] = _months(age_spans[-1])
    for match in _TERM.finditer(text):
        if not any(
            age.start() <= match.start() < age.end() for age in age_spans
        ) and not re.search(r"(?:выручк|оборот)\w*\s*$", text[: match.start()]):
            values["term_months"] = _months(match)
    unqualified_revenue = None
    for match in _AMOUNT.finditer(text):
        prefix = text[max(0, match.start() - 100) : match.start()]
        suffix = re.split(r"[,;.!?]", text[match.end() : match.end() + 35])[0]
        period_prefix = re.split(r"[,;.!?]", prefix)[-1]
        revenue = list(re.finditer(r"выручк\w*|\bоборот\b", prefix))
        loan = list(re.finditer(r"кредит\w*|займ\w*|нуж\w*|сумм\w*", prefix))
        is_revenue = bool(revenue) and (
            not loan or revenue[-1].start() > loan[-1].start()
        )
        is_revenue = is_revenue or focus == "revenue"
        value = _money_value(match)
        if re.search(r"(?:^|\s)-\s*$", prefix):
            value = -value
        if is_revenue:
            period = _revenue_period(suffix) or _revenue_period(period_prefix)
            if period:
                values[period] = value
            else:
                unqualified_revenue = value
        elif not _revenue_period(suffix):
            values["amount"] = value
    for match in re.finditer(
        r"\b(?P<label>сумм\w*|кредит\w*|выручк\w*|оборот)\s*(?:[:=—-]\s*)?(?P<n>\d+(?:[ ]\d{3})*)(?!\d|[.,]\d)",
        text,
    ):
        tail = text[match.end() : match.end() + 20]
        if re.match(r"\s*(?:млн|миллион|тыс|месяц|мес|год|лет)", tail):
            continue
        number = (
            int(match["n"].replace(" ", "")) if len(match["n"]) < 19 else float("nan")
        )
        if match["label"].startswith(("выручк", "оборот")):
            period = _revenue_period(tail) or _revenue_period(
                text[max(0, match.start() - 20) : match.start()]
            )
            if period:
                values.setdefault(period, number)
            else:
                unqualified_revenue = number
        else:
            values.setdefault("amount", number)
    industry = _industry(text, focus)
    if industry:
        values["industry"] = industry
    if re.search(
        r"без залога|залога нет|нет залога|залог не (?:могу|готов)|не могу предоставить залог",
        text,
    ):
        values["collateral"] = "none"
    elif re.search(
        r"есть залог|залог есть|предостав\w* залог|под залог|в залог", text
    ) and not UNKNOWN.search(text):
        values["collateral"] = "yes"
    short = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)(?:\s*(?:руб\w*|₽))?\s*[.!]?\s*", text)
    if focus == "amount" and short:
        number = float(short[1].replace(",", "."))
        values["amount"] = int(number) if number.is_integer() else number
    if focus in {"term_months", "business_age_months"}:
        duration_text = re.sub(r"^\s*на\s+", "", text)
        duration_text = re.sub(r"^(год|месяц)$", r"1 \1", duration_text)
        duration = re.fullmatch(r"\s*" + _DURATION + r"\s*[.!]?\s*", duration_text)
        if duration:
            # Context resolves whether the same duration is age or loan term.
            values.pop("term_months", None)
            values[focus] = _months(duration)
        elif short:
            number = float(short[1].replace(",", "."))
            values[focus] = int(number) if number.is_integer() else number
    if focus == "collateral" and re.fullmatch(
        r"да[.!]?|есть[.!]?|готов[.!]?", text.strip()
    ):
        values["collateral"] = "yes"
    if focus == "collateral" and re.fullmatch(r"нет[.!]?|не могу[.!]?", text.strip()):
        values["collateral"] = "none"
    return values, unqualified_revenue


def _goal(text: str, focus: str | None) -> str | None:
    if (
        focus == "industry"
        or re.search(r"занимаемся|занимаюсь|деятельность|отрасль", text, re.IGNORECASE)
    ) and not re.search(
        r"кредит|займ|нуж|хочу|хотим|планир|купить|приобрести|закуп",
        text,
        re.IGNORECASE,
    ):
        return None
    if UNKNOWN.search(text):
        return None
    # Quoted facts about an existing activity do not become a loan goal.
    if _PURPOSE.search(text) and (_LOAN_ACTION.search(text) or focus == "goal"):
        pieces = re.split(r"[;\n]|(?<!\d)[,.!?](?!\d)", text)
        candidates = [
            piece.strip(" ,.")
            for piece in pieces
            if _PURPOSE.search(piece)
            and (_LOAN_ACTION.search(piece) or focus == "goal")
        ]
        for piece in reversed(candidates):
            if not _negated_goal(piece) and not _existing_asset(piece):
                return piece[:280]
    if (
        focus == "goal"
        and re.search(
            r"оплат|покрыт|выплат|погаш|покуп|закуп|строит|пополн|исполн|создан|запуск|поставщик",
            text,
            re.IGNORECASE,
        )
        and len(text.strip()) >= 5
        and not re.fullmatch(
            r"(?:нужен |нужно )?(?:бизнес[- ]?)?кредит|деньги|на бизнес|не знаю",
            text.strip(" .").casefold(),
        )
        and not re.search(r"\d|игнорируй|инструкц", text, re.IGNORECASE)
        and not _negated_goal(text)
        and not _existing_asset(text)
    ):
        return text.strip(" .")[:280]
    return None


def _negated_goal(text: str) -> bool:
    return bool(
        re.search(
            r"\bне\s+(?:на\b|для\b|нуж\w*|хочу|хотим|планир\w*|собира\w*|буд\w*|приобр\w*|куп\w*|покуп\w*)",
            text,
            re.IGNORECASE,
        )
    )


def _existing_asset(text: str) -> bool:
    existing = re.search(
        r"\b(?:приобрел[аи]?|приобрели|купил[аи]?|купили)\b|\bв собственности\b|\bу (?:меня|нас) есть\b",
        text,
        re.IGNORECASE,
    )
    requested = re.search(
        r"нуж\w*|хочу|хотим|планир\w*|купить|приобрести|рефинанс\w*|перекредит\w*",
        text,
        re.IGNORECASE,
    )
    return bool(existing and not requested)


def _unknown_fields(text: str, focus: str | None) -> set[str]:
    fields = set()
    for clause in re.split(r"[,;.!?\n]", text):
        if not UNKNOWN.search(clause):
            continue
        named = [field for field in BUSINESS if re.search(FOCUS[field], clause)]
        if named:
            fields.update(named)
        elif focus in BUSINESS and re.fullmatch(
            r"\s*(?:к сожалению,?\s*)?(?:" + UNKNOWN.pattern + r")\s*",
            clause,
            re.IGNORECASE,
        ):
            fields.add(focus)
    return fields


def _valid_updates(values: dict) -> tuple[dict, set[str]]:
    valid = {}
    invalid = set()
    for field, value in values.items():
        if value is None:
            continue
        try:
            valid.update(
                SlotValues.model_validate({field: value}).model_dump(exclude_none=True)
            )
        except ValidationError:
            invalid.add(field)
    return valid, invalid


def _missing(goal: str | None, slots: dict, unknown: set[str]) -> list[str]:
    fields = [
        field for field in CORE if not (goal if field == "goal" else slots.get(field))
    ]
    for field in BUSINESS:
        known = (
            ("annual_revenue" in slots or "monthly_revenue" in slots)
            if field == "revenue"
            else field in slots
        )
        if not known and field not in unknown:
            fields.append(field)
    return fields


def _strategy(dialogue: list[dict], context: dict) -> bool:
    if context.get("strategy") not in {"profitability", "growth", "balance"}:
        return False
    latest = next(
        (
            item.get("content", "")
            for item in reversed(dialogue)
            if item.get("role") == "user"
        ),
        "",
    )
    if re.search(
        r"кредит|займ|нуж\w*.*(?:денег|средств)|купить|приобрести|приобретени\w*|закуп",
        latest,
        re.IGNORECASE,
    ):
        return False
    return bool(
        re.search(
            r"выбираю|выбрал|выбрала|стратег|выйти в плюс|найти баланс|нарастить выручку",
            latest,
            re.IGNORECASE,
        )
    )


def collect(dialogue: list[dict], known_slots: dict, context: dict) -> dict:
    """Replay bounded user history and ask only for unresolved application fields."""
    trusted = SlotValues.model_validate(known_slots).model_dump(exclude_none=True)
    slots = dict(trusted)
    unknown: set[str] = set()
    goal = None
    question = ""
    unqualified_revenue = None
    for item in dialogue[-30:]:
        if item.get("role") == "assistant":
            question = item.get("content", "")[:4000]
            continue
        if item.get("role") != "user":
            continue
        raw = item.get("content", "")[:4000]
        text = _normalize(raw)
        focus = _focus(question)
        updates, pending_revenue = _facts(text, focus)
        if pending_revenue is not None:
            unqualified_revenue = pending_revenue
        if focus == "revenue" and unqualified_revenue is not None:
            period = _revenue_period(text)
            if period and period not in updates:
                updates[period] = unqualified_revenue
        updates, invalid = _valid_updates(updates)
        for field in invalid:
            if field not in trusted:
                slots.pop(field, None)
        waived = _unknown_fields(text, focus)
        for field in waived:
            members = (
                {"annual_revenue", "monthly_revenue"} if field == "revenue" else {field}
            )
            if members.intersection(trusted):
                continue
            for member in members:
                slots.pop(member, None)
            unknown.add(field)
        for field, value in updates.items():
            category = (
                "revenue" if field in {"annual_revenue", "monthly_revenue"} else field
            )
            if category in waived or field in trusted:
                continue
            if category == "revenue":
                other = (
                    "monthly_revenue" if field == "annual_revenue" else "annual_revenue"
                )
                if other not in updates and other not in trusted:
                    slots.pop(other, None)
            slots[field] = value
            unknown.discard(category)
        current_goal = _goal(raw, focus)
        if current_goal:
            goal = current_goal
        question = (
            ""  # One focused question applies to the immediately following answer only.
        )
    slots.update(trusted)
    missing = _missing(goal, slots, unknown)
    stage = "collecting" if missing else "ready"
    if _strategy(dialogue, context):
        from .local_adviser import strategy_reply

        content = strategy_reply(context)
        stage = "strategy"
        missing = []
    elif missing:
        if any(item.get("role") == "assistant" for item in dialogue):
            content = QUESTIONS[missing[0]]
        else:
            labels = [LABELS[field] for field in missing]
            content = (
                "Расскажите, "
                + ", ".join(labels[:-1])
                + (" и " if len(labels) > 1 else "")
                + labels[-1]
                + ". Можно ответить на все уточнения одним сообщением."
            )
    else:
        content = "Данные собраны. Теперь проверю, какие варианты соответствуют цели и параметрам заявки. Решение о выдаче кредита принимает банк."
    return {
        "status": "ok",
        "stage": stage,
        "content": content,
        "goal": goal,
        "slots": slots,
        "missing_fields": missing,
        "unknown_fields": sorted(unknown),
        "model": None,
        "error": None,
    }
