"""Живость воркеров для healthcheck в docker compose: `docker compose up --wait` ждёт, пока все
сервисы станут healthy. Отключённая проверка (`healthcheck: disable`) в части версий compose
валит `--wait` ошибкой «has no healthcheck configured» — так упал CI; поэтому у воркеров
настоящая проверка по пульсу."""

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.cli import worker
from app.modules.applications.infrastructure.config import applications_settings

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def heartbeat(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "worker.alive"
    monkeypatch.setattr(applications_settings, "WORKER_HEARTBEAT_FILE", path)
    return path


async def test_working_worker_is_alive(heartbeat: Path):
    assert worker.check()[0] is False, "до запуска пульса нет"
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.2, stop.set)
    await worker.work(stop, poll_seconds=0.05)
    alive, message = worker.check()
    assert alive and "жив" in message


def test_stale_heartbeat_means_hung_worker(heartbeat: Path):
    worker.beat()
    old = time.time() - applications_settings.WORKER_HEARTBEAT_MAX_AGE_SECONDS - 5
    os.utime(heartbeat, (old, old))
    alive, message = worker.check()
    assert not alive and "завис" in message


def run(args: list[str], heartbeat: Path) -> subprocess.CompletedProcess:
    env = os.environ | {"WORKER_HEARTBEAT_FILE": str(heartbeat)}
    return subprocess.run(
        [sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60
    )


def test_check_command_exit_codes(tmp_path: Path):
    alive = tmp_path / "alive"
    alive.write_text(str(time.time()))
    assert run(["-m", "app.cli.worker", "--check"], alive).returncode == 0
    assert run(["-m", "app.cli.worker", "--check"], tmp_path / "missing").returncode == 1

    model = [str(ROOT / "tools" / "ml_file_worker_example.py"), "--check", "--heartbeat"]
    assert run([*model, str(alive)], alive).returncode == 0
    assert run([*model, str(tmp_path / "missing")], alive).returncode == 1


def test_compose_services_have_real_healthchecks():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "disable: true" not in compose, "отключённая проверка ломает docker compose up --wait"
    assert compose.count('app.cli.worker", "--check"') == 1
    assert compose.count('ml_file_worker_example.py", "--check"') == 1
