"""Воркер конвейера заявок: выполняет отложенные шаги — повторные запросы к источникам, которые
не ответили, и шаги, упавшие с ошибкой (app/modules/applications/application/pipeline.py), —
и закрывает заявки, у которых прошёл срок действия клиента (EXPIRED).

    python -m app.cli.worker           # работать, пока не остановят (Ctrl+C, SIGTERM)
    python -m app.cli.worker --once    # один проход по очереди — для отладки
    python -m app.cli.worker --check   # жив ли запущенный воркер (healthcheck в docker compose)

Воркеров можно запустить несколько: задачи раздаются через SELECT … FOR UPDATE SKIP LOCKED.
Остановка мягкая: начатая задача доделывается, новые не берутся. Если процесс всё же убит
посреди шага, задача вернётся в очередь, когда истечёт её аренда (pipeline.LEASE).

Живость — по пульсу: воркер обновляет файл WORKER_HEARTBEAT_FILE на каждом проходе очереди
и между задачами; --check проверяет, что пульс свежее WORKER_HEARTBEAT_MAX_AGE_SECONDS.
"""

import argparse
import asyncio
import contextlib
import logging
import signal
import sys
import time

from app.core import idempotency
from app.core.database import catalog_engine, core_engine
from app.core.logging import configure_logging
from app.core.models_registry import load_all_models
from app.modules.applications.application import pipeline
from app.modules.applications.infrastructure.config import applications_settings

logger = logging.getLogger("app.worker")


PURGE_EVERY_SECONDS = 600  # как часто удалять просроченные ключи Idempotency-Key


def beat() -> None:
    """Пульс: воркер жив и проходит очередь. Не записался — не повод останавливать работу."""
    with contextlib.suppress(OSError):
        applications_settings.WORKER_HEARTBEAT_FILE.write_text(str(time.time()), encoding="utf-8")


def check() -> tuple[bool, str]:
    """Жив ли воркер: пульс есть и свежее WORKER_HEARTBEAT_MAX_AGE_SECONDS."""
    path, max_age = (
        applications_settings.WORKER_HEARTBEAT_FILE,
        applications_settings.WORKER_HEARTBEAT_MAX_AGE_SECONDS,
    )
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return False, f"нет пульса воркера ({path}): воркер не запущен"
    if age > max_age:
        return False, f"воркер завис: последний проход очереди {age:.0f} с назад (допустимо {max_age:.0f} с)"
    return True, f"воркер жив: последний проход очереди {age:.0f} с назад"


async def work(stop: asyncio.Event, poll_seconds: float) -> None:
    def keep_going() -> bool:  # между задачами одного прохода — тоже пульс: проход бывает долгим
        beat()
        return stop.is_set()

    purged_at = expired_at = 0.0
    while not stop.is_set():
        beat()
        if time.monotonic() - expired_at >= applications_settings.EXPIRE_EVERY_SECONDS:
            expired_at = time.monotonic()
            try:
                if closed := await pipeline.expire_due():
                    logger.info("Закрыто заявок по истечении срока: %s", closed)
            except Exception:
                logger.exception("Просроченные заявки не закрыты — попробуем позже")
        if time.monotonic() - purged_at >= PURGE_EVERY_SECONDS:
            purged_at = time.monotonic()
            with contextlib.suppress(Exception):  # не удалось — попробуем в следующий раз
                if removed := await idempotency.purge_expired():
                    logger.info("Удалено просроченных ключей Idempotency-Key: %s", removed)
        try:
            done = await pipeline.run_due(should_stop=keep_going)
        except Exception:  # БД недоступна и т. п.: воркер не падает, а пробует снова
            logger.exception("Очередь не прочитана — повторим через %s с", poll_seconds)
            done = 0
        if done:
            logger.info("Выполнено задач: %s", done)
            continue  # возможно, в очереди есть ещё
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=poll_seconds)


async def main(once: bool) -> None:
    load_all_models()  # заявка ссылается на таблицы других модулей — их модели нужны в metadata
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):  # в Windows сигналы так не ловятся — там Ctrl+C
            loop.add_signal_handler(signum, stop.set)
    try:
        if once:
            logger.info("Выполнено задач: %s", await pipeline.run_due())
            logger.info("Закрыто заявок по истечении срока: %s", await pipeline.expire_due())
            return
        poll_seconds = applications_settings.WORKER_POLL_SECONDS
        logger.info("Воркер конвейера запущен, очередь проверяется каждые %s с", poll_seconds)
        await work(stop, poll_seconds)
        logger.info("Воркер остановлен")
    finally:
        await catalog_engine.dispose()
        await core_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Воркер конвейера заявок")
    parser.add_argument("--once", action="store_true", help="один проход по очереди и выход")
    parser.add_argument("--check", action="store_true", help="жив ли запущенный воркер: код выхода 0 или 1")
    args = parser.parse_args()
    if args.check:
        alive, message = check()
        print(message)
        sys.exit(0 if alive else 1)
    configure_logging()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main(args.once))
