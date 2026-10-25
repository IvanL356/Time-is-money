"""Verify shipped local model bytes using only stdlib; also catches unreadable files."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(root: Path = ROOT, manifest: dict | None = None):
    if manifest is None:
        manifest = json.loads((root / "deployment/model-manifest.json").read_text())
    for name, expected in manifest.items():
        path = root / name
        if path.is_symlink() or path.stat().st_size != expected["bytes"]:
            raise ValueError("model artifact size/type changed")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected["sha256"]:
            raise ValueError("model artifact digest changed")
    return len(manifest)


if __name__ == "__main__":
    print("LOCAL MODEL ARTIFACTS VERIFIED", verify())
