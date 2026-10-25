"""Reproducible fine-tuning; checkpoint selection uses development data only."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from torch.utils.data import DataLoader, Dataset
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

from .data import load_split
from .device import MAX_LEN, SEED, pick_device
from .labels import ID2LABEL, INTENT_LABELS, LABEL2ID


class IntentDataset(Dataset):
    def __init__(self, texts, labels, tokenizer):
        self.encoded = tokenizer(
            list(texts),
            truncation=True,
            padding="max_length",
            max_length=MAX_LEN,
            return_tensors="pt",
        )
        self.labels = torch.tensor([LABEL2ID[x] for x in labels], dtype=torch.long)

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, index):
        return {
            **{k: v[index] for k, v in self.encoded.items()},
            "labels": self.labels[index],
        }


def set_seed(seed=SEED):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


@torch.no_grad()
def predict_logits(model, loader, device):
    model.eval()
    logits = []
    labels = []
    for batch in loader:
        labels.append(batch.pop("labels").numpy())
        logits.append(
            model(**{k: v.to(device) for k, v in batch.items()}).logits.cpu().numpy()
        )
    return np.concatenate(logits), np.concatenate(labels)


def softmax(logits):
    values = np.exp(logits - logits.max(axis=1, keepdims=True))
    return values / values.sum(axis=1, keepdims=True)


def eval_split(y_true, logits):
    pred = logits.argmax(1)
    labels = list(range(len(INTENT_LABELS)))
    return {
        "accuracy": float((pred == y_true).mean()),
        "macro_f1": float(
            f1_score(y_true, pred, labels=labels, average="macro", zero_division=0)
        ),
        "classification_report": classification_report(
            y_true,
            pred,
            labels=labels,
            target_names=INTENT_LABELS,
            output_dict=True,
            zero_division=0,
        ),
        "confusion_matrix": confusion_matrix(y_true, pred, labels=labels).tolist(),
    }


def calibrate(logits, labels):
    # Scalar temperature minimises development NLL. No evaluation input is read.
    temperatures = np.geomspace(0.5, 5.0, 181)
    nll = lambda t: float(
        -np.log(softmax(logits / t)[np.arange(len(labels)), labels].clip(1e-12)).mean()
    )
    temperature = float(min(temperatures, key=nll))
    probs = softmax(logits / temperature)
    # Keep raw intent unchanged; abstention requests clarification rather than
    # selecting a product. Maximise dev coverage subject to 95% precision among
    # accepted product decisions. This is a development estimate, not a guarantee.
    pred = probs.argmax(1)
    ordered = np.sort(probs, axis=1)
    product = pred != LABEL2ID["consultation"]
    candidates = []
    for confidence in np.arange(0.55, 0.951, 0.025):
        for margin in [0.1, 0.15, 0.18, 0.2, 0.25, 0.3, 0.4]:
            accepted = (
                product
                & (ordered[:, -1] >= confidence)
                & ((ordered[:, -1] - ordered[:, -2]) >= margin)
            )
            count = int(accepted.sum())
            accuracy = (
                float((pred[accepted] == labels[accepted]).mean()) if count else 0.0
            )
            score = (
                accuracy >= 0.95 and count >= 5,
                count if accuracy >= 0.95 else 0,
                accuracy,
                -float(confidence),
                -margin,
            )
            candidates.append((score, float(confidence), margin, count, accuracy))
    best = max(candidates, key=lambda row: row[0])
    return {
        "temperature": temperature,
        "confidence_threshold": best[1],
        "margin_threshold": best[2],
        "source": "data/neural/dev.csv only; historical gold treated as development",
        "policy": "Maximum dev accepted-product coverage at >=95% accepted-product accuracy; minimum confidence .55 and margin .10. Raw intent is unchanged.",
        "dev_nll_before": nll(1),
        "dev_nll_after": nll(temperature),
        "dev_accepted_products": best[3],
        "dev_accepted_product_accuracy": best[4],
        "dev_product_coverage": best[3] / max(int(product.sum()), 1),
    }


def train(out_dir, base_model, epochs=6, batch_size=32, lr=2e-5, data_path=None):
    if out_dir.exists() and any(out_dir.iterdir()):
        raise ValueError(
            "Refusing to overwrite existing checkpoint; use a new --out-dir"
        )
    data_path = (
        Path(data_path)
        if data_path
        else Path(__file__).resolve().parents[2] / "data/neural"
    )
    set_seed()
    torch.set_num_threads(4)
    device = pick_device()
    train_df = load_split("train.csv", data_path)
    dev_df = load_split("dev.csv", data_path)
    if set(train_df["id"]) & set(dev_df["id"]):
        raise ValueError("train/dev identity leakage")
    if set(train_df["family"]) & set(dev_df["family"]):
        raise ValueError("train/dev scenario leakage")
    tokenizer = AutoTokenizer.from_pretrained(base_model, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        base_model, local_files_only=True
    )
    if {int(k): v for k, v in model.config.id2label.items()} != ID2LABEL:
        raise ValueError("checkpoint label order mismatch")
    model.to(device)
    train_loader = DataLoader(
        IntentDataset(train_df.text, train_df.label, tokenizer),
        batch_size=batch_size,
        shuffle=True,
        generator=torch.Generator().manual_seed(SEED),
    )
    dev_loader = DataLoader(
        IntentDataset(dev_df.text, dev_df.label, tokenizer), batch_size=64
    )
    initial_logits, dev_y = predict_logits(model, dev_loader, device)
    initial = eval_split(dev_y, initial_logits)
    print(
        f"BASELINE device={device} dev_macro_f1={initial['macro_f1']:.4f}", flush=True
    )
    groups = [
        {
            "params": [p for n, p in model.named_parameters() if "classifier" not in n],
            "lr": lr,
        },
        {
            "params": [p for n, p in model.named_parameters() if "classifier" in n],
            "lr": lr * 2,
        },
    ]
    optimizer = torch.optim.AdamW(groups, weight_decay=0.01)
    scheduler = get_linear_schedule_with_warmup(
        optimizer, int(len(train_loader) * epochs * 0.08), len(train_loader) * epochs
    )
    best_score = (-1.0, float("-inf"))
    best_state = None
    history = []
    best_epoch = 0
    for epoch in range(1, epochs + 1):
        model.train()
        loss_sum = 0.0
        count = 0
        for batch in train_loader:
            batch = {k: v.to(device) for k, v in batch.items()}
            optimizer.zero_grad(set_to_none=True)
            logits = model(
                input_ids=batch["input_ids"], attention_mask=batch["attention_mask"]
            ).logits
            loss = torch.nn.functional.cross_entropy(
                logits, batch["labels"], label_smoothing=0.03
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            scheduler.step()
            loss_sum += loss.item() * len(batch["labels"])
            count += len(batch["labels"])
        dev_logits, dev_y = predict_logits(model, dev_loader, device)
        metrics = eval_split(dev_y, dev_logits)
        nll = float(
            -np.log(
                softmax(dev_logits)[np.arange(len(dev_y)), dev_y].clip(1e-12)
            ).mean()
        )
        row = {
            "epoch": epoch,
            "train_loss": loss_sum / count,
            "dev_macro_f1": metrics["macro_f1"],
            "dev_nll": nll,
        }
        history.append(row)
        print(json.dumps(row), flush=True)
        score = (metrics["macro_f1"], -nll)
        if score > best_score:
            best_score = score
            best_epoch = epoch
            best_state = {
                k: v.detach().cpu().clone() for k, v in model.state_dict().items()
            }
    model.load_state_dict(best_state)
    logits, labels = predict_logits(model, dev_loader, device)
    out_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out_dir, max_shard_size="50MB")
    tokenizer.save_pretrained(out_dir)
    calibration = calibrate(logits, labels)
    (out_dir / "calibration.json").write_text(
        json.dumps(calibration, ensure_ascii=False, indent=2)
    )
    import sklearn
    import transformers

    metrics = {
        "seed": SEED,
        "base_checkpoint": str(base_model),
        "base_weights_sha256": hashlib.sha256(
            (Path(base_model) / "model.safetensors").read_bytes()
        ).hexdigest(),
        "device": str(device),
        "epochs": epochs,
        "batch_size": batch_size,
        "lr": lr,
        "max_len": MAX_LEN,
        "n_train": len(train_df),
        "n_dev": len(dev_df),
        "labels": list(INTENT_LABELS),
        "selection": "development macro-F1, tie-break development NLL; no evaluation data accessed",
        "baseline_dev": initial,
        "dev": eval_split(labels, logits),
        "best_epoch": best_epoch,
        "history": history,
        "data_manifest": json.loads((Path(data_path) / "manifest.json").read_text()),
        "versions": {
            "torch": torch.__version__,
            "transformers": transformers.__version__,
            "sklearn": sklearn.__version__,
        },
        "weights_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out_dir.glob("*.safetensors"))
        },
    }
    (out_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2)
    )
    print(
        f"MODEL_TRAINED best_epoch={best_epoch} baseline_dev={initial['macro_f1']:.4f} dev={metrics['dev']['macro_f1']:.4f}",
        flush=True,
    )
    return metrics


def main():
    parser = argparse.ArgumentParser()
    root = Path(__file__).resolve().parents[2]
    parser.add_argument("--out-dir", type=Path, default=root / "models/rubert-tiny2-v2")
    parser.add_argument("--base-model", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=root / "data/neural")
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=2e-5)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.lr <= 0:
        parser.error("epochs, batch-size, lr must be positive")
    train(
        args.out_dir,
        args.base_model,
        args.epochs,
        args.batch_size,
        args.lr,
        args.data_dir,
    )


if __name__ == "__main__":
    main()
