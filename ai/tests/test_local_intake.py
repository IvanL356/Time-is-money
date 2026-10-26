"""Local intake behavior: provenance, corrections and unambiguous field collection."""

import socket

import httpx
import pytest

from credit_intent.local_intake import collect

FULL = "ООО, торговля. Бизнесу 3 года, выручка 24 млн в год, залога нет. Нужен кредит 1.5 млн на закупку товара на 12 месяцев."


def history(*messages):
    return [{"role": role, "content": text} for role, text in messages]


def ask(question, answer, *, known=None):
    return collect(history(("assistant", question), ("user", answer)), known or {}, {})


def test_complete_first_packet_without_network_or_local_model(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("local intake must not use network or inference")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(httpx.Client, "post", forbidden)
    result = collect(history(("user", FULL)), {}, {})
    assert result["status"] == "ok" and result["stage"] == "ready"
    assert result["missing_fields"] == [] and result["unknown_fields"] == []
    assert result["model"] is None and result["error"] is None
    assert result["slots"] == {
        "legal_form": "ooo",
        "industry": "торговля",
        "business_age_months": 36,
        "annual_revenue": 24000000,
        "collateral": "none",
        "amount": 1500000,
        "term_months": 12,
    }
    assert "закупку товара" in result["goal"]


def test_initial_checklist_contains_all_missing_in_one_paragraph_without_rating():
    result = collect([], {}, {})
    assert result["stage"] == "collecting"
    assert len(result["missing_fields"]) == 8
    assert all(
        word in result["content"]
        for word in [
            "кредит",
            "сумма",
            "срок",
            "форма",
            "занимается",
            "выручка",
            "давно",
            "залог",
        ]
    )
    assert "\n" not in result["content"] and "•" not in result["content"]
    assert "рейтинг" not in result["content"]
    assert "одним сообщением" in result["content"]


def test_backend_facts_never_overwritten_or_reasked():
    known = {
        "legal_form": "ip",
        "industry": "пекарня",
        "annual_revenue": 30000000,
        "business_age_months": 60,
        "collateral": "yes",
        "credit_rating": "B",
    }
    result = collect(history(("user", FULL + " Рейтинг A.")), known, {})
    assert all(result["slots"][key] == value for key, value in known.items())
    initial = collect([], known, {})
    assert initial["missing_fields"] == ["goal", "amount", "term_months"]
    assert "правовая" not in initial["content"] and "выручка" not in initial["content"]


@pytest.mark.parametrize(
    "question,answer,key,value",
    [
        ("Какая сумма кредита нужна?", "500000", "amount", 500000),
        ("Какая сумма кредита нужна?", "Пятьсот тысяч рублей", "amount", 500000),
        ("На какой срок нужен кредит?", "12", "term_months", 12),
        ("На какой срок нужен кредит?", "два года", "term_months", 24),
        ("Как давно работает бизнес?", "три года", "business_age_months", 36),
        ("Как давно работает бизнес?", "18", "business_age_months", 18),
        ("Какая правовая форма: ИП или ООО?", "ИП", "legal_form", "ip"),
        (
            "Чем занимается бизнес?",
            "Изготовление музыкальных инструментов",
            "industry",
            "изготовление музыкальных инструментов",
        ),
        ("Есть ли залог?", "Нет", "collateral", "none"),
        ("Есть ли залог?", "Да", "collateral", "yes"),
    ],
)
def test_focused_short_answers_are_assigned_only_to_question(
    question, answer, key, value
):
    assert ask(question, answer)["slots"][key] == value


@pytest.mark.parametrize("answer", ["12", "500000", "три года"])
def test_ambiguous_short_reply_after_full_checklist_has_no_implicit_field(answer):
    intro = collect([], {}, {})["content"]
    result = ask(intro, answer)
    assert "amount" not in result["slots"]
    assert "term_months" not in result["slots"]
    assert "business_age_months" not in result["slots"]


def test_assistant_facts_are_not_user_facts():
    result = ask(
        "У вас ООО, бизнесу 3 года, выручка 24 млн в год, нужен кредит 1.5 млн на 12 месяцев.",
        "Да",
    )
    assert result["slots"] == {} and result["goal"] is None


def test_age_reply_never_becomes_loan_term():
    result = ask("Как давно работает бизнес?", "На три года")
    assert result["slots"].get("business_age_months") == 36
    assert "term_months" not in result["slots"]


@pytest.mark.parametrize(
    "message,age,term",
    [
        ("Бизнесу 5 лет, нужен кредит на закупку товара", 60, None),
        ("ООО, нужен кредит на закупку товара на год", None, 12),
        ("Бизнес работает 2 года, кредит нужен на 6 месяцев", 24, 6),
        ("Бизнесу три с половиной года, кредит на полгода", 42, 6),
    ],
)
def test_age_and_loan_term_remain_separate(message, age, term):
    result = collect(history(("user", message)), {}, {})
    assert result["slots"].get("business_age_months") == age
    assert result["slots"].get("term_months") == term


@pytest.mark.parametrize(
    "message,annual,monthly",
    [
        ("Годовая выручка 24 млн рублей", 24000000, None),
        ("Выручка два миллиона в месяц", None, 2000000),
        ("Выручка 2 млн", None, None),
        ("Оборотный кредит 2 млн", None, None),
    ],
)
def test_revenue_period_and_loan_amount_are_not_confused(message, annual, monthly):
    result = collect(history(("user", message)), {}, {})
    assert result["slots"].get("annual_revenue") == annual
    assert result["slots"].get("monthly_revenue") == monthly
    if "Оборотный" in message:
        assert result["slots"]["amount"] == 2000000


def test_revenue_period_followup_resolves_previous_unqualified_value():
    result = collect(
        history(
            ("assistant", "Какая выручка в месяц или за год?"),
            ("user", "2 млн"),
            ("assistant", "Укажите выручку и период?"),
            ("user", "В месяц"),
        ),
        {},
        {},
    )
    assert result["slots"]["monthly_revenue"] == 2000000
    assert "amount" not in result["slots"]


def test_word_numbers_and_compound_money():
    result = collect(
        history(
            (
                "user",
                "Нужно два миллиона триста тысяч рублей на закупку товара на двадцать четыре месяца. Бизнесу пять лет.",
            )
        ),
        {},
        {},
    )
    assert result["slots"]["amount"] == 2300000
    assert result["slots"]["term_months"] == 24
    assert result["slots"]["business_age_months"] == 60


def test_latest_user_corrections_win_with_original_goal_quote():
    result = collect(
        history(
            ("user", FULL),
            (
                "user",
                "Теперь нужны два миллиона рублей на покупку оборудования на три года.",
            ),
        ),
        {},
        {},
    )
    assert result["slots"]["amount"] == 2000000 and result["slots"]["term_months"] == 36
    assert "покупку оборудования" in result["goal"]
    assert "два миллиона" in result["goal"]


def test_generic_need_credit_is_not_a_concrete_goal():
    result = ask("На что именно нужен кредит?", "Нужен кредит")
    assert result["goal"] is None and "goal" in result["missing_fields"]


@pytest.mark.parametrize(
    "message",
    [
        "Здравствуйте, хочу приобрести квартиру.",
        "Хочу купить квартиру",
        "Планирую приобрести помещение",
        "Нужно приобрести оборудование",
        "Хотим приобрести земельный участок",
        "Хочу купить жилой дом",
        "Нужны средства на приобретение автомобиля",
    ],
)
def test_explicit_acquisition_goal_is_not_asked_again(message):
    result = ask("На что именно нужен кредит?", message)
    assert result["goal"] and result["goal"] in message
    assert "goal" not in result["missing_fields"]
    assert result["missing_fields"][0] == "amount"
    assert result["slots"] == {}
    assert result["stage"] == "collecting"


def test_acquisition_goal_is_understood_before_any_focused_question():
    result = collect(
        history(("user", "Здравствуйте, хочу приобрести квартиру.")), {}, {}
    )
    assert result["goal"] == "хочу приобрести квартиру"
    assert "goal" not in result["missing_fields"]
    assert result["slots"] == {}


def test_acquisition_correction_replaces_previous_goal_without_changing_numbers():
    result = collect(
        history(("user", FULL), ("user", "Нет, хочу приобрести квартиру.")), {}, {}
    )
    assert result["goal"] == "хочу приобрести квартиру"
    assert result["slots"]["amount"] == 1500000
    assert result["slots"]["term_months"] == 12


@pytest.mark.parametrize(
    "message",
    [
        "Не хочу приобрести квартиру",
        "Я не хочу купить квартиру",
        "Приобретать квартиру не планирую",
        "Занимаемся покупкой квартир",
        "Деятельность — приобретение и продажа недвижимости",
        "Мы уже приобрели квартиру",
    ],
)
def test_negated_or_existing_acquisition_is_not_a_requested_goal(message):
    assert collect(history(("user", message)), {}, {})["goal"] is None


@pytest.mark.parametrize(
    "message",
    [
        "Я не хочу купить квартиру",
        "Не на покупку квартиры",
        "Мы уже приобрели квартиру",
        "У меня есть квартира",
        "Квартира в собственности",
    ],
)
def test_goal_question_does_not_turn_negated_acquisition_into_goal(message):
    assert ask("На что нужен кредит?", message)["goal"] is None


@pytest.mark.parametrize(
    "question,answer,field,value",
    [
        (
            "Понимаю вашу цель — покупка квартиры. Какая сумма нужна?",
            "3000000",
            "amount",
            3000000,
        ),
        (
            "Вы хотите приобрести квартиру. На какой срок нужен кредит?",
            "24",
            "term_months",
            24,
        ),
        (
            "Уточним параметры бизнеса. Какая выручка в месяц или за год? Укажите сумму и период.",
            "2 млн в месяц",
            "monthly_revenue",
            2000000,
        ),
    ],
)
def test_contextual_acknowledgement_does_not_hide_short_answer_focus(
    question, answer, field, value
):
    result = ask(question, answer)
    assert result["slots"][field] == value


def test_multiple_actual_questions_remain_ambiguous_for_bare_answer():
    result = ask("Какая сумма нужна? На какой срок?", "12")
    assert result["slots"] == {}


def test_standalone_business_activity_does_not_replace_previous_goal():
    result = collect(
        history(
            ("user", FULL),
            ("assistant", "Чем занимается бизнес?"),
            ("user", "Производство оборудования"),
        ),
        {},
        {},
    )
    assert "закупку товара" in result["goal"]
    assert result["slots"]["industry"] == "производство оборудования"


def test_followup_asks_only_one_still_missing_field():
    result = ask("На какой срок нужен кредит?", "Нужен 1 млн на закупку товара на год")
    assert result["missing_fields"][0] == "legal_form"
    assert result["content"] == "Какая правовая форма у бизнеса: ИП, ООО или АО?"
    assert "выручк" not in result["content"] and "рейтинг" not in result["content"]


def test_unknown_business_field_is_waived_until_user_provides_fact():
    result = collect(
        history(
            ("user", FULL.replace("Бизнесу 3 года, ", "")),
            ("assistant", "Как давно работает бизнес?"),
            ("user", "Не знаю"),
        ),
        {},
        {},
    )
    assert result["stage"] == "ready"
    assert result["unknown_fields"] == ["business_age_months"]
    assert "business_age_months" not in result["slots"]
    corrected = collect(
        history(
            ("assistant", "Как давно работает бизнес?"),
            ("user", "Не знаю"),
            ("user", "Уточнил: бизнесу 5 лет"),
        ),
        {},
        {},
    )
    assert corrected["slots"]["business_age_months"] == 60
    assert corrected["unknown_fields"] == []


def test_unknown_core_fields_never_count_as_ready():
    result = ask("Какая сумма кредита нужна?", "Не знаю")
    assert (
        "amount" in result["missing_fields"]
        and "amount" not in result["unknown_fields"]
    )


def test_unknown_bare_answer_to_multi_question_does_not_waive_every_field():
    result = ask(collect([], {}, {})["content"], "Не знаю")
    assert result["unknown_fields"] == []


def test_explicit_unknown_fields_and_known_zero_revenue():
    result = collect(
        history(("user", "Выручку не знаю. Возраст бизнеса неизвестен. Залога нет.")),
        {},
        {},
    )
    assert result["unknown_fields"] == ["business_age_months", "revenue"]
    assert result["slots"]["collateral"] == "none"
    zero = collect(history(("user", "Выручка 0 рублей в месяц")), {}, {})
    assert zero["slots"]["monthly_revenue"] == 0
    assert "revenue" not in zero["missing_fields"]


@pytest.mark.parametrize(
    "message", ["Нужно 0 рублей на товар", "Нужно -500000 рублей на товар"]
)
def test_invalid_amount_is_not_accepted(message):
    assert "amount" not in collect(history(("user", message)), {}, {})["slots"]


@pytest.mark.parametrize("term", ["0 месяцев", "361 месяц", "1000 лет"])
def test_invalid_term_stays_missing(term):
    result = collect(history(("user", "Нужен 1 млн на товар на " + term)), {}, {})
    assert "term_months" in result["missing_fields"]


def test_invalid_later_term_cannot_keep_old_valid_term():
    result = collect(
        history(("user", FULL), ("user", "Срок теперь на 0 месяцев")), {}, {}
    )
    assert "term_months" in result["missing_fields"]


def test_persisted_strategy_does_not_swallow_credit_request():
    result = collect(history(("user", FULL)), {}, {"strategy": "growth"})
    assert result["stage"] == "ready"


def test_explicit_strategy_uses_local_adviser(monkeypatch):
    from credit_intent import local_adviser

    calls = []
    monkeypatch.setattr(
        local_adviser,
        "strategy_reply",
        lambda context: calls.append(context) or "Совет по выбранной стратегии",
    )
    context = {"strategy": "balance", "company": {"annual_revenue": 24000000}}
    result = collect(history(("user", "Выбираю стратегию «Найти баланс»")), {}, context)
    assert (
        result["stage"] == "strategy"
        and result["content"] == "Совет по выбранной стратегии"
    )
    assert calls == [context]


def test_amount_before_revenue_uses_its_own_units_and_subject():
    message = "Нужны деньги на покупку оборудования, срок кредита — 12 месяцев, сумма — 500 тысяч рублей, ООО, выручка в месяц 2 млн, бизнесу 3 года, отрасль машиностроение, залога нет."
    result = collect(history(("user", message)), {}, {})
    assert result["stage"] == "ready"
    assert result["slots"]["amount"] == 500000
    assert result["slots"]["monthly_revenue"] == 2000000


def test_ruble_symbol_is_a_money_unit():
    assert (
        collect(history(("user", "Нужен кредит 500 ₽ на товар на год")), {}, {})[
            "slots"
        ]["amount"]
        == 500
    )


def test_each_revenue_value_keeps_its_explicit_period():
    result = collect(history(("user", "Выручка 24 млн в год, а в месяц 2 млн")), {}, {})
    assert result["slots"]["annual_revenue"] == 24000000
    assert result["slots"]["monthly_revenue"] == 2000000


def test_revenue_correction_removes_outdated_other_period():
    result = collect(
        history(
            ("user", "Выручка 24 млн в год"), ("user", "Теперь выручка 3 млн в месяц")
        ),
        {},
        {},
    )
    assert result["slots"]["monthly_revenue"] == 3000000
    assert "annual_revenue" not in result["slots"]


def test_activity_description_with_prepositions_is_not_a_credit_goal():
    result = ask("Чем занимается бизнес?", "Производством оборудования для станков")
    assert result["goal"] is None
    assert result["slots"]["industry"] == "производством оборудования для станков"


def test_unknown_unrelated_information_does_not_waive_age():
    result = ask("Как давно работает бизнес?", "Не знаю число сотрудников")
    assert result["unknown_fields"] == []
    assert "business_age_months" in result["missing_fields"]


@pytest.mark.parametrize("answer", ["Кофейня", "Привет", "Нужны деньги", "Для бизнеса"])
def test_goal_question_requires_purpose_not_a_greeting_or_activity(answer):
    assert ask("На что именно нужен кредит?", answer)["goal"] is None


@pytest.mark.parametrize(
    "message", ["Срок на -3 месяца", "Срок на минус три месяца", "Срок на 1.5 месяца"]
)
def test_invalid_later_duration_clears_old_local_value(message):
    result = collect(history(("user", FULL), ("user", message)), {}, {})
    assert "term_months" in result["missing_fields"]


def test_new_goal_after_negated_old_goal_replaces_it():
    result = collect(
        history(
            ("user", FULL), ("user", "Не на закупку товара, теперь на оборудование")
        ),
        {},
        {},
    )
    assert "оборудование" in result["goal"]
    assert "товара" not in result["goal"]


def test_custom_specific_purpose_is_kept_as_quote():
    result = ask("На что именно нужен кредит?", "Оплата поставщику за материалы")
    assert result["goal"] == "Оплата поставщику за материалы"


def test_bare_money_is_allowed_with_an_explicit_label_only():
    result = collect(
        history(
            (
                "user",
                "Сумма: 1500000, срок кредита 12 месяцев. Годовая выручка 24000000.",
            )
        ),
        {},
        {},
    )
    assert result["slots"]["amount"] == 1500000
    assert result["slots"]["annual_revenue"] == 24000000
    unrelated = collect(history(("user", "Номер заявки 123456")), {}, {})
    assert "amount" not in unrelated["slots"]


@pytest.mark.parametrize(
    "question,answer,field",
    [
        ("На какой срок нужен кредит?", "3.5", "term_months"),
        ("Как давно работает бизнес?", "-3", "business_age_months"),
        ("Какая сумма кредита нужна?", "1.5", "amount"),
    ],
)
def test_fractional_bare_months_or_rubles_are_not_silently_truncated(
    question, answer, field
):
    assert field not in ask(question, answer)["slots"]


def test_huge_invalid_financial_number_is_bounded_and_does_not_crash():
    result = collect(
        history(("user", "Нужен кредит " + "9" * 1000 + " млн на товар")), {}, {}
    )
    assert "amount" not in result["slots"] and result["stage"] == "collecting"


def test_full_interview_replays_history_until_all_required_data_is_collected():
    messages = []
    initial = collect(messages, {}, {})
    messages.append({"role": "assistant", "content": initial["content"]})
    answers = [
        "Нужен кредит",
        "Закупка древесины",
        "Два миллиона рублей",
        "Два года",
        "ИП",
        "Производство музыкальных инструментов",
        "Полтора миллиона в месяц",
        "Семь лет",
        "Нет",
    ]
    for index, answer in enumerate(answers):
        messages.append({"role": "user", "content": answer})
        result = collect(messages, {}, {})
        if index < len(answers) - 1:
            assert result["stage"] == "collecting"
            assert result["content"].count("?") == 1
            messages.append({"role": "assistant", "content": result["content"]})
    assert result["stage"] == "ready"
    assert result["goal"] == "Закупка древесины"
    assert result["slots"] == {
        "amount": 2000000,
        "term_months": 24,
        "legal_form": "ip",
        "industry": "производство музыкальных инструментов",
        "monthly_revenue": 1500000,
        "business_age_months": 84,
        "collateral": "none",
    }
