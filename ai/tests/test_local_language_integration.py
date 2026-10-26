"""Generated wording must not change loan facts or the classifier's lazy boundary."""

import pytest

from credit_intent import chat


def test_generated_question_preserves_bare_answer_and_database_facts(monkeypatch):
    from credit_intent import local_language

    monkeypatch.setenv("CREDIT_DIALOGUE_BACKEND", "local")
    questions = []

    def phrase(dialogue, fields, facts, fallback):
        questions.append(fields[:1])
        assert dialogue[-1]["role"] == "user"
        assert facts["goal"]
        content = {
            "amount": "Какую сумму кредита вы хотите получить?",
            "term_months": "На какой срок вы хотите взять кредит?",
        }.get(fields[0], fallback)
        return {"content": content, "backend": "qwen2.5-0.5b-local", "error": None}

    monkeypatch.setattr(local_language, "converse_question", phrase)
    company = {
        "legal_form": "ip",
        "activity": "торговля",
        "annual_revenue": 20_000_000,
        "business_age_months": 36,
        "has_collateral": False,
    }
    payload = {
        "context": {"company": company},
        "messages": [
            {"role": "assistant", "content": "Расскажите цель, сумму и срок кредита."},
            {"role": "user", "content": "Нужен кредит на закупку товара"},
        ],
    }

    def forbidden():
        pytest.fail("incomplete package must not load RuBERT")

    first = chat.reply_to_chat(payload, forbidden)
    assert questions == [["amount"]]
    assert first["question_backend"] == "qwen2.5-0.5b-local"
    payload["messages"].extend(
        [
            {"role": "assistant", "content": first["content"]},
            {"role": "user", "content": "1000000"},
        ]
    )
    second = chat.reply_to_chat(payload, forbidden)
    assert questions[-1] == ["term_months"]
    assert second["extracted"]["amount"] == 1_000_000
    assert second["business"]["business_age_months"] == 36
    assert second["business"]["annual_revenue"] == 20_000_000


def test_complete_packet_does_not_call_language_model(monkeypatch):
    from credit_intent import local_language

    monkeypatch.setenv("CREDIT_DIALOGUE_BACKEND", "local")
    monkeypatch.setattr(
        local_language,
        "converse_question",
        lambda *args: pytest.fail("ready packet must not ask another question"),
    )
    monkeypatch.setattr(
        chat,
        "retrieve_catalog",
        lambda *args, **kwargs: {"status": "no_matches", "products": []},
    )

    class Classifier:
        def predict_with_agent(self, text, consult=False):
            return {"intent": "working_capital", "needs_clarification": False}

    result = chat.reply_to_chat(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Нужен 1 млн на закупку товара на 12 месяцев. ИП, торговля, бизнесу 3 года, годовая выручка 20 млн, без залога.",
                }
            ]
        },
        Classifier,
    )
    assert result["stage"] == "ready"
    assert result["extracted"]["purpose"] == "working_capital"
