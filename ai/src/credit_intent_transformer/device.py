from __future__ import annotations

import os

import torch

MAX_LEN = 128
BASE_MODEL = "cointegrated/rubert-tiny2"
BASE_MODEL_LARGE = "DeepPavlov/rubert-base-cased"
SEED = 20261016


def pick_device() -> torch.device:
    configured = os.getenv("CREDIT_INTENT_DEVICE", "auto").strip().lower()
    if configured not in {"auto", "cpu", "cuda", "mps"}:
        raise ValueError("CREDIT_INTENT_DEVICE must be auto, cpu, cuda or mps")
    if configured == "cpu":
        return torch.device("cpu")
    if configured == "cuda":
        if not torch.cuda.is_available():
            raise ValueError("CUDA was requested but is unavailable")
        return torch.device("cuda")
    if configured == "mps":
        if not torch.backends.mps.is_available():
            raise ValueError("MPS was requested but is unavailable")
        return torch.device("mps")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")
