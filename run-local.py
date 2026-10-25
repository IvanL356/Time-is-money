#!/usr/bin/env python3
"""Локальный стенд без Docker: ИИ-ассистент, бэкенд и фронтенд одной командой.

    python run-local.py setup    # один раз: окружения Python, npm-пакеты, SQLite с демо-данными
    python run-local.py          # запуск; остановка — Ctrl+C

Адреса: сайт http://127.0.0.1:5173 (Vite проксирует /assistant и /api на бэкенд),
бэкенд http://127.0.0.1:8000/docs, ИИ http://127.0.0.1:8089/health.
Нужны Python 3.12–3.14 и Node.js 20.19+ (как у фронтенда).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AI, BACKEND, FRONTEND = ROOT / "ai", ROOT / "backend", ROOT / "frontend"
WINDOWS = os.name == "nt"
AI_URL, BACKEND_URL, SITE_URL = "http://127.0.0.1:8089", "http://127.0.0.1:8000", "http://127.0.0.1:5173"


def venv_python(project: Path) -> Path:
    return project / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def npm() -> str:
    found = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not found:
        sys.exit("Не найден npm: установите Node.js 20.19+ (https://nodejs.org)")
    return found


def run(command: list[str | Path], cwd: Path, env: dict | None = None) -> None:
    print(f"  $ {' '.join(map(str, command))}", flush=True)
    subprocess.run([str(part) for part in command], cwd=cwd, env=env, check=True)


def ensure_venv(project: Path) -> Path:
    python = venv_python(project)
    if not python.exists():
        run([sys.executable, "-m", "venv", ".venv"], project)
        run([python, "-m", "pip", "install", "--quiet", "--upgrade", "pip"], project)
    return python


def setup() -> None:
    print("1/4 Бэкенд: окружение Python", flush=True)
    python = ensure_venv(BACKEND)
    run([python, "-m", "pip", "install", "--quiet", "-r", "requirements-dev.txt"], BACKEND)

    print("2/4 ИИ-ассистент: окружение Python и PyTorch для CPU (~250 МБ)", flush=True)
    python = ensure_venv(AI)
    # Колёса PyTorch без CUDA — с официального индекса: модель работает на процессоре
    run(
        [python, "-m", "pip", "install", "--quiet", "--index-url", "https://download.pytorch.org/whl/cpu",
         "torch==2.14.1"],
        AI,
    )
    run([python, "-m", "pip", "install", "--quiet", "-r", "requirements-neural.txt"], AI)

    print("3/4 Фронтенд: npm-пакеты", flush=True)
    run([npm(), "ci", "--no-audit", "--no-fund"], FRONTEND)

    print("4/4 Базы бэкенда: SQLite с демо-компаниями и каталогом", flush=True)
    prepare_backend_db()
    print("\nГотово. Запуск: python run-local.py")


def prepare_backend_db() -> None:
    """Без .env бэкенда — локальные SQLite-файлы и демо-данные; есть .env — только догнать миграции."""
    python = venv_python(BACKEND)
    if (BACKEND / ".env").exists():
        run([python, "-m", "app.cli.db_setup"], BACKEND)
    else:
        run([python, "-m", "app.cli.db_setup", "--sqlite"], BACKEND)


def ai_env() -> dict:
    return os.environ | {
        "PYTHONPATH": str(AI / "src"),
        "PYTHONUNBUFFERED": "1",
        "CREDIT_DIALOGUE_BACKEND": "local",
        "CREDIT_INTENT_BACKEND": "transformer",
        "CREDIT_INTENT_DEVICE": "cpu",
        "CREDIT_INTENT_THREADS": "2",
        # Каталог кредитов ИИ читает у бэкенда — тот же, по которому бэкенд строит карточки
        "CREDIT_CATALOG_URL": f"{BACKEND_URL}/api",
        "CREDIT_EXCHANGE_DB": str(AI / ".data" / "exchange.sqlite3"),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "TOKENIZERS_PARALLELISM": "false",
    }


def backend_env() -> dict:
    # Поверх backend/.env: ответы даёт ИИ-ассистент по HTTP
    return os.environ | {
        "PYTHONUNBUFFERED": "1",
        "ASSISTANT_BACKEND": "ml",
        "ML_TRANSPORT": "http",
        "ML_HTTP_URL": AI_URL,
        "SCORER_BACKEND": "rule_based",
    }


def frontend_env() -> dict:
    # Настоящий бэкенд вместо mock-режима; адреса относительные — их проксирует Vite
    return os.environ | {"VITE_ASSISTANT_MOCK": "false", "VITE_ASSISTANT_URL": "", "VITE_API_URL": "/api"}


def pipe(name: str, process: subprocess.Popen) -> None:
    for line in process.stdout:
        print(f"[{name}] {line}", end="", flush=True)


def wait_ready(url: str, processes: list[tuple[str, subprocess.Popen]], timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for name, process in processes:
            if process.poll() is not None:
                raise SystemExit(f"{name} остановился с кодом {process.returncode} — см. вывод выше")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.5)
    raise SystemExit(f"{url} не ответил за {timeout:.0f} с")


def start() -> None:
    missing = [p for p in (venv_python(AI), venv_python(BACKEND), FRONTEND / "node_modules") if not p.exists()]
    if missing:
        sys.exit("Сначала подготовьте стенд: python run-local.py setup\nНе найдено: " + ", ".join(map(str, missing)))
    prepare_backend_db()

    services = [
        ("ai", AI, [venv_python(AI), "-m", "uvicorn", "credit_intent.app:app", "--host", "127.0.0.1",
                    "--port", "8089"], ai_env(), f"{AI_URL}/health"),
        ("backend", BACKEND, [venv_python(BACKEND), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                              "--port", "8000"], backend_env(), f"{BACKEND_URL}/ready"),
        ("frontend", FRONTEND, [npm(), "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173",
                                "--strictPort"], frontend_env(), SITE_URL),
    ]
    processes: list[tuple[str, subprocess.Popen]] = []
    try:
        for name, cwd, command, env, ready_url in services:
            process = subprocess.Popen(
                [str(part) for part in command], cwd=cwd, env=env, text=True, encoding="utf-8",
                errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            processes.append((name, process))
            threading.Thread(target=pipe, args=(name, process), daemon=True).start()
            wait_ready(ready_url, processes)
            print(f"[{name}] готов: {ready_url}", flush=True)
        print(f"\nСтенд работает: {SITE_URL}  (Swagger бэкенда — {BACKEND_URL}/docs). Остановка — Ctrl+C\n", flush=True)
        while all(process.poll() is None for _, process in processes):
            time.sleep(1)
        stopped = next(name for name, process in processes if process.poll() is not None)
        print(f"\n{stopped} остановился — гашу остальные", flush=True)
    except KeyboardInterrupt:
        print("\nОстанавливаю…", flush=True)
    finally:
        for _, process in reversed(processes):
            if process.poll() is None:
                if WINDOWS:  # npm запускает дочерний node: гасим всё дерево процессов
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
                else:
                    process.terminate()
        for _, process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", nargs="?", choices=["start", "setup"], default="start")
    args = parser.parse_args()
    if args.command == "setup":
        setup()
    else:
        start()


if __name__ == "__main__":
    main()
