"""Load the trained intent classifier and return a cabinet-ready payload."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import joblib

from .labels import INTENT_LABELS, LABEL_TITLES, LABEL_TO_PRODUCT_HINT
from .slots import extract_slots

DEFAULT_MODEL = (
    Path(__file__).resolve().parents[2] / "models" / "intent_classifier.joblib"
)
LOW_CONFIDENCE = 0.55
CLOSE_TOP2_GAP = 0.18


class CreditIntentClassifier:
    def __init__(self, model_path: Path | str = DEFAULT_MODEL):
        self.model_path = Path(model_path)
        self.pipeline = joblib.load(self.model_path)
        self.classes_ = list(self.pipeline.classes_)

    def predict(self, text: str) -> dict:
        if not text or not str(text).strip():
            raise ValueError("text is empty")
        series = [str(text).strip()]
        pred = str(self.pipeline.predict(series)[0])
        proba = self.pipeline.predict_proba(series)[0]
        scores = {
            label: float(proba[self.classes_.index(label)])
            for label in self.classes_
            if label in INTENT_LABELS
        }
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        confidence = float(ranked[0][1])
        second = float(ranked[1][1]) if len(ranked) > 1 else 0.0
        needs_clarification = (
            pred == "consultation"
            or confidence < LOW_CONFIDENCE
            or (confidence - second) < CLOSE_TOP2_GAP
        )
        payload = {
            "intent": pred,
            "title": LABEL_TITLES[pred],
            "confidence": confidence,
            "needs_clarification": needs_clarification,
            "product_hint": LABEL_TO_PRODUCT_HINT[pred],
            "scores": {k: v for k, v in ranked},
            "top2": [
                {"intent": k, "title": LABEL_TITLES[k], "confidence": v}
                for k, v in ranked[:2]
            ],
            "backend": "linearsvc",
        }
        extracted = extract_slots(series[0])
        payload["slots"] = extracted["slots"]
        payload["missing_slots"] = extracted["missing_slots"]
        return payload

    def predict_with_agent(self, text: str, consult: bool = True) -> dict:
        payload = self.predict(text)
        if consult and payload["needs_clarification"]:
            from .chat import consult as run_consult

            payload["agent"] = run_consult(str(text).strip(), payload)
        else:
            payload["agent"] = None
        return payload


def repl(clf: CreditIntentClassifier) -> None:
    print("LinearSVC кредитный интент. Пустая строка или Ctrl-D — выход.")
    print("Модель не одобряет кредит, только подсказывает продукт.\n")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            return
        try:
            print(
                json.dumps(clf.predict_with_agent(line), ensure_ascii=False, indent=2)
            )
        except ValueError as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Predict SME credit intent")
    parser.add_argument(
        "text", nargs="*", help="фраза предпринимателя; без аргументов — интерактив"
    )
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument(
        "--no-agent", action="store_true", help="не вызывать LLM-консультанта"
    )
    args = parser.parse_args()
    clf = CreditIntentClassifier(args.model)
    use_agent = not args.no_agent
    if args.text:
        print(
            json.dumps(
                clf.predict_with_agent(" ".join(args.text), consult=use_agent),
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if sys.stdin.isatty():
        repl(clf)
        return
    raw = sys.stdin.read().strip()
    if not raw:
        parser.error(
            "передай текст аргументом, в stdin или запусти без аргументов в терминале"
        )
    print(
        json.dumps(
            clf.predict_with_agent(raw, consult=use_agent), ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
