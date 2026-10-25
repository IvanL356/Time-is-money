"""Load the fine-tuned transformer and return the cabinet predict payload."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from credit_intent.slots import extract_slots

from .device import MAX_LEN, pick_device
from .labels import INTENT_LABELS, LABEL_TITLES, LABEL_TO_PRODUCT_HINT

DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "models" / "rubert-tiny2-v2"


class CreditIntentTransformer:
    def __init__(
        self, model_path: Path | str = DEFAULT_MODEL, device: torch.device | None = None
    ):
        self.model_path = Path(model_path)
        if not (self.model_path / "config.json").exists():
            raise FileNotFoundError(f"model not found at {self.model_path}")
        self.temperature = 1.0
        self.confidence_threshold = 0.55
        self.margin_threshold = 0.18
        calibration_path = self.model_path / "calibration.json"
        if calibration_path.exists():
            calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
            self.temperature = float(calibration["temperature"])
            self.confidence_threshold = float(
                calibration.get("confidence_threshold", 0.55)
            )
            self.margin_threshold = float(calibration.get("margin_threshold", 0.18))
            if not np.isfinite(self.temperature) or self.temperature <= 0:
                raise ValueError("invalid calibration temperature")
            if (
                not 0 <= self.confidence_threshold <= 1
                or not 0 <= self.margin_threshold <= 1
            ):
                raise ValueError("invalid clarification thresholds")
        threads = int(os.getenv("CREDIT_INTENT_THREADS", "2"))
        if not 1 <= threads <= 64:
            raise ValueError("CREDIT_INTENT_THREADS must be between 1 and 64")
        torch.set_num_threads(threads)
        self.device = device or pick_device()
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model_path, local_files_only=True
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            self.model_path, local_files_only=True
        )
        self.model.to(self.device)
        self.model.eval()
        self.id2label = {int(k): v for k, v in self.model.config.id2label.items()}

        self.classes_ = list(INTENT_LABELS)
        if set(self.id2label.values()) != set(INTENT_LABELS):
            raise ValueError("checkpoint label mapping does not match credit intents")

    @torch.no_grad()
    def predict(self, text: str) -> dict:
        if not text or not str(text).strip():
            raise ValueError("text is empty")
        encoded = self.tokenizer(
            str(text).strip(),
            truncation=True,
            padding="max_length",
            max_length=MAX_LEN,
            return_tensors="pt",
        )
        encoded = {k: v.to(self.device) for k, v in encoded.items()}
        logits = self.model(**encoded).logits.detach().cpu().numpy()[0]
        logits = logits / self.temperature
        shifted = logits - logits.max()
        proba = np.exp(shifted)
        proba = proba / proba.sum()
        scores = {
            self.id2label[i]: float(proba[i])
            for i in range(len(proba))
            if self.id2label[i] in INTENT_LABELS
        }
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        pred = ranked[0][0]
        confidence = float(ranked[0][1])
        needs_clarification = (
            confidence < self.confidence_threshold
            or confidence - ranked[1][1] < self.margin_threshold
            or pred == "consultation"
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
            "backend": "transformer",
        }
        extracted = extract_slots(str(text).strip())
        payload.update(extracted)
        return payload

    def predict_with_agent(self, text: str, consult: bool = True) -> dict:
        payload = self.predict(text)
        if consult and payload["needs_clarification"]:
            from credit_intent.chat import consult as run_consult

            payload["agent"] = run_consult(text.strip(), payload)
        else:
            payload["agent"] = None
        return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Predict SME credit intent (transformer)"
    )
    parser.add_argument("text", nargs="+", help="utterance from the entrepreneur")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    clf = CreditIntentTransformer(args.model)
    print(json.dumps(clf.predict(" ".join(args.text)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
