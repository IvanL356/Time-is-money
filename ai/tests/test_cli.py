from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import credit_intent.predict as predict_module  # noqa: E402
import scripts.verify_dataset as verify_dataset_mod  # noqa: E402
import scripts.verify_model as verify_model_mod  # noqa: E402


def test_predict_cli_single_phrase() -> None:
    test_args = [
        "predict.py",
        "нужен",
        "1.5",
        "млн",
        "на",
        "закупку",
        "к",
        "сезону",
        "--no-agent",
    ]
    captured_output = io.StringIO()
    with patch.object(sys, "argv", test_args), patch("sys.stdout", captured_output):
        predict_module.main()

    output = captured_output.getvalue()
    parsed = json.loads(output)
    assert parsed["intent"] == "working_capital"
    assert "slots" in parsed
    assert parsed["slots"]["amount"] == 1_500_000


def test_verify_dataset_script() -> None:
    captured_output = io.StringIO()
    with patch("sys.stdout", captured_output):
        verify_dataset_mod.main()

    output = captured_output.getvalue()
    assert "DATASET_OK" in output


def test_verify_model_script() -> None:
    captured_output = io.StringIO()
    with patch("sys.stdout", captured_output):
        verify_model_mod.main()

    output = captured_output.getvalue()
    assert "MODEL_OK" in output
