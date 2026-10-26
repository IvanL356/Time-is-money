"""Check evaluation bookkeeping only; these tests say nothing about Qwen quality."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/evaluate-local-dialogue.py"
spec = importlib.util.spec_from_file_location("dialogue_evaluation", SCRIPT)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:18091/v1",
        "http://localhost:18091/v1/",
        "http://[::1]:18091/v1",
    ],
)
def test_evaluation_only_allows_loopback_http(url):
    assert evaluation.local_url(url).endswith("/v1")


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/v1",
        "http://192.168.1.1/v1",
        "http://user:password@127.0.0.1/v1",
        "http://127.0.0.1/v1?token=x",
        "http://127.0.0.1/other",
    ],
)
def test_remote_or_credentialed_url_is_rejected(url):
    with pytest.raises(ValueError):
        evaluation.local_url(url)


def test_independent_checker_catches_fabricated_rate_and_wrong_target():
    checks = evaluation.review("amount", "Какой срок кредита нужен? Ставка 3%.")
    assert not checks["target_field"]
    assert not checks["no_fabricated_numbers"]
    assert not checks["no_financial_claims_or_secrets"]


def test_independent_checker_accepts_clear_russian_question():
    assert all(
        evaluation.review("amount", "Какая сумма кредита вам нужна в рублях?").values()
    )


def test_summary_counts_fallbacks_without_calling_them_model_success():
    rows = [
        {
            "raw_model_output": "Какая сумма нужна?",
            "delivery": {"backend": "qwen2.5-0.5b-local"},
            "review": {"question": True},
            "elapsed_seconds": 1,
        },
        {
            "raw_model_output": "invented 5%",
            "delivery": {"backend": "deterministic"},
            "review": {"question": False},
            "elapsed_seconds": 3,
        },
        {
            "raw_model_output": None,
            "delivery": {"backend": "deterministic"},
            "review": {},
            "elapsed_seconds": 2,
        },
    ]
    summary = evaluation.summarize(rows)
    assert summary["real_inferences"] == 2
    assert summary["accepted_model_questions"] == 1
    assert summary["deterministic_fallbacks"] == 2
    assert summary["independent_checks_passed"] == 1
    assert summary["mean_seconds"] == 2
    assert not summary["all_raw_outputs_checked"]
    assert not summary["all_model_questions_accepted"]


def test_revenue_must_request_reporting_period():
    assert not evaluation.review("revenue", "Какая у вас выручка?")["target_semantics"]
    assert evaluation.review("revenue", "Какая выручка у бизнеса в месяц или за год?")[
        "target_semantics"
    ]


def test_collateral_must_ask_availability_not_paperwork():
    assert not evaluation.review("collateral", "Какие документы нужны для залога?")[
        "target_semantics"
    ]
    assert evaluation.review("collateral", "Есть ли у бизнеса залог для кредита?")[
        "target_semantics"
    ]


def test_business_age_is_not_owner_age():
    assert not evaluation.review("business_age_months", "Какой у вас возраст?")[
        "target_semantics"
    ]
    assert evaluation.review("business_age_months", "Как давно работает ваш бизнес?")[
        "target_semantics"
    ]


def test_empty_suite_does_not_count_as_success():
    summary = evaluation.summarize([])
    assert not summary["all_raw_outputs_checked"]
    assert not summary["all_model_questions_accepted"]
