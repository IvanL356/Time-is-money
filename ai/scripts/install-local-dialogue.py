#!/usr/bin/env python3
"""Install the pinned public Qwen GGUF and optional CPU-only llama.cpp server."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "deployment/qwen/manifest.json").read_text(encoding="utf-8"))
DEFAULT_CACHE = Path.home() / ".cache/alfa-local-dialogue"


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fetch(url: str, target: Path, expected_sha: str, expected_size: int) -> None:
    """Verify existing files too; publish downloaded bytes only after validation."""
    if target.exists():
        if (
            target.is_symlink()
            or target.stat().st_size != expected_size
            or digest(target) != expected_sha
        ):
            raise ValueError(
                f"Existing artifact does not match manifest: {target.name}"
            )
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
            temporary = Path(output.name)
            with opener.open(url, timeout=90) as response:
                shutil.copyfileobj(response, output, length=1024 * 1024)
        if (
            temporary.stat().st_size != expected_size
            or digest(temporary) != expected_sha
        ):
            raise ValueError(f"Download does not match manifest: {target.name}")
        temporary.chmod(0o644)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def docker(context: str | None, *arguments: str) -> None:
    command = ["docker"]
    if context:
        command += ["--context", context]
    subprocess.run(command + list(arguments), check=True)


def install(cache: Path, context: str | None, build: bool, start: bool) -> dict:
    model, runtime = SPEC["model"], SPEC["runtime"]
    model_dir = cache / model["repository"].split("/")[-1] / model["revision"]
    model_path = model_dir / model["filename"]
    fetch(
        f"https://huggingface.co/{model['repository']}/resolve/{model['revision']}/{model['filename']}",
        model_path,
        model["sha256"],
        model["bytes"],
    )
    for name in ("QWEN-LICENSE.txt", "manifest.json"):
        shutil.copyfile(ROOT / "deployment/qwen" / name, model_dir / name)
    if build or start:
        source = cache / f"llama-{runtime['revision'][:8]}.tar.gz"
        fetch(
            f"https://codeload.github.com/{runtime['repository']}/tar.gz/{runtime['revision']}",
            source,
            runtime["source_sha256"],
            runtime["source_bytes"],
        )
        with tempfile.TemporaryDirectory(prefix="qwen-build-", dir=cache) as directory:
            build_dir = Path(directory)
            shutil.copyfile(
                ROOT / "deployment/qwen/Dockerfile", build_dir / "Dockerfile"
            )
            shutil.copyfile(source, build_dir / "llama-source.tar.gz")
            for name in ("LLAMA-LICENSE.txt", "QWEN-LICENSE.txt", "manifest.json"):
                shutil.copyfile(ROOT / "deployment/qwen" / name, build_dir / name)
            docker(
                context,
                "build",
                "--build-arg",
                f"LLAMA_SOURCE_SHA256={runtime['source_sha256']}",
                "-t",
                runtime["image"],
                str(build_dir),
            )
    if start:
        # An existing named container is intentionally never replaced automatically.
        docker(
            context,
            "run",
            "--detach",
            "--name",
            "alfa-qwen-cpu",
            "--cpus",
            "2",
            "--memory",
            "1280m",
            "--memory-swap",
            "1280m",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=32m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "-p",
            "127.0.0.1:18091:8080",
            "--mount",
            f"type=bind,source={model_dir},target=/models,readonly",
            runtime["image"],
        )
    return {
        "model_dir": str(model_dir),
        "model_path": str(model_path),
        "sha256": model["sha256"],
        "image": runtime["image"],
        "endpoint": "http://127.0.0.1:18091/v1" if start else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--docker-context", default=None)
    parser.add_argument(
        "--build", action="store_true", help="Build the pinned CPU server image"
    )
    parser.add_argument(
        "--start",
        action="store_true",
        help="Build and start an isolated localhost server",
    )
    arguments = parser.parse_args()
    print(
        json.dumps(
            install(
                arguments.cache_dir.expanduser().resolve(),
                arguments.docker_context,
                arguments.build,
                arguments.start,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
