"""Windows host launcher: UTF-8, dependency checks, then the Linux Docker stack.

Only the Python standard library runs on Windows. Torch, Transformers and
llama.cpp run in the same pinned Linux images used on other hosts.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def host_environment() -> dict[str, str]:
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def capture(command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )


def preflight(env: dict[str, str], *, docker_required: bool = True) -> None:
    if sys.version_info < (3, 11, 8):
        raise RuntimeError(
            "Install Python 3.11.8 or newer. No AI pip packages are needed on Windows."
        )
    if not shutil.which("git"):
        raise RuntimeError(
            "Git for Windows is missing. Install it and reopen the terminal."
        )
    repository = capture(["git", "rev-parse", "--show-toplevel"], env)
    if repository.returncode:
        raise RuntimeError(
            "Use a Git checkout, not a ZIP: git clone --branch ai https://github.com/IvanL356/smart-credit-office-for-business.git"
        )
    if not docker_required:
        return
    if not shutil.which("docker"):
        raise RuntimeError(
            "Install and start Docker Desktop with WSL 2 / Linux containers."
        )
    engine = capture(["docker", "info", "--format", "{{.OSType}}"], env)
    if engine.returncode:
        raise RuntimeError(
            "Docker is unavailable. Start Docker Desktop and wait for its engine to be ready."
        )
    if engine.stdout.strip() != "linux":
        raise RuntimeError(
            "Select Linux containers in Docker Desktop (the Windows containers engine is unsupported)."
        )
    compose = capture(["docker", "compose", "version", "--short"], env)
    if compose.returncode and shutil.which("docker-compose"):
        compose = capture(["docker-compose", "version", "--short"], env)
    version = re.search(r"(?:^|\s)v?(\d+)\.", compose.stdout)
    if compose.returncode or not version or int(version[1]) < 2:
        raise RuntimeError(
            "Docker Compose v2 or newer is required; update Docker Desktop."
        )


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="up",
        choices=("doctor", "prepare", "up", "down", "smoke"),
    )
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--docker-context")
    args = parser.parse_args()
    env = host_environment()
    if args.docker_context:
        env["DOCKER_CONTEXT"] = args.docker_context
    try:
        preflight(env, docker_required=args.action != "prepare")
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(f"Startup check failed: {error}", file=sys.stderr)
        return 1
    if args.action == "doctor":
        print(
            "Ready: Python host + Git + Docker Linux engine + Compose v2+. UTF-8 enabled."
        )
        return 0
    command = [
        sys.executable,
        "-X",
        "utf8",
        str(ROOT / "scripts/local-stack.py"),
        args.action,
    ]
    if args.build:
        command.append("--build")
    if args.docker_context:
        command += ["--docker-context", args.docker_context]
    return subprocess.run(command, cwd=ROOT, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
