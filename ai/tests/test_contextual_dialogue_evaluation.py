"""Verify regression oracle sensitivity; these tests never establish model quality."""

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "contextual_verifier",
    Path(__file__).parents[1] / "scripts/verify-contextual-dialogue.py",
)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def reply(
    content="Понял, хотите приобрести квартиру. Какая сумма кредита вам нужна?",
    **updates,
):
    payload = {
        "content": content,
        "stage": "collecting",
        "missing_fields": ["amount", "term_months", "legal_form"],
        "question_backend": "qwen2.5-0.5b-local",
        "extracted": {"purpose": None, "amount": None, "term_months": None},
    }
    payload.update(updates)
    return {"status": "ok", "payload": payload}


def test_contextual_question_passes_without_fabricated_facts():
    assert all(
        verifier.checks(reply(), target="amount", context_word="квартир").values()
    )


def test_exact_screenshot_failure_is_red():
    result = verifier.checks(
        reply(
            "Подскажите, пожалуйста, на что именно нужен кредит?",
            missing_fields=["goal", "amount"],
        ),
        target="amount",
        context_word="квартир",
    )
    assert not result["goal_retained"]
    assert not result["does_not_reask_goal"]
    assert not result["expected_next_field"]
    assert not result["context_acknowledged"]


def test_generic_rephrased_template_does_not_prove_context_awareness():
    result = verifier.checks(
        reply("Какая сумма кредита вам нужна?"), target="amount", context_word="квартир"
    )
    assert result["asks_expected_field"]
    assert not result["context_acknowledged"]


def test_fallback_is_not_counted_as_real_qwen_reply():
    assert not verifier.checks(
        reply(question_backend="deterministic"), target="amount"
    )["actual_qwen_delivery"]


def test_made_up_approval_or_rate_is_rejected():
    result = verifier.checks(
        reply("Вам одобрен кредит под ставку 5%. Какая сумма нужна?"), target="amount"
    )
    assert not result["no_invented_approval_or_rates"]


def test_lost_short_answer_amount_is_detected():
    result = verifier.checks(
        reply("На какой срок нужен кредит?", missing_fields=["term_months"]),
        target="term_months",
        amount=3_000_000,
    )
    assert not result["amount_retained"]


def test_ten_years_must_be_120_months():
    data = reply(
        "Какая у бизнеса правовая форма?",
        missing_fields=["legal_form"],
        extracted={"amount": 3_000_000, "term_months": 10, "purpose": None},
    )
    result = verifier.checks(data, target="legal_form", amount=3_000_000, months=120)
    assert not result["term_retained"]


def test_premature_classifier_or_catalog_is_detected():
    data = reply(
        prediction={"intent": "investment"},
        extracted={"purpose": "real_estate"},
        catalog={"products": [{"id": "fake"}]},
    )
    result = verifier.checks(data, target="amount")
    assert not result["no_premature_classification"]
    assert not result["no_products_or_prediction"]


def test_trusted_profile_fields_must_not_be_asked_again():
    result = verifier.checks(
        reply(
            missing_fields=["amount", "legal_form"],
            business={"business_age_months": 36},
        ),
        target="amount",
        profile=True,
    )
    assert not result["known_profile_skipped"]
    assert result["known_profile_preserved"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://127.0.0.1:18089/chat",
        "http://user:key@localhost:18089",
        "http://localhost:18089?key=bad",
    ],
)
def test_no_remote_or_credentialed_evaluation(url):
    with pytest.raises(ValueError):
        verifier.local_url(url)


def test_loopback_origin_is_allowed():
    assert verifier.local_url("http://127.0.0.1:18089/") == "http://127.0.0.1:18089"
