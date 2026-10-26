"""Эталонный воркер модели для файлового обмена с бэкендом (только стандартная библиотека).

Для ML-команды: замените handle_chat / handle_score / handle_explain вызовом своей модели —
протокол обмена, включая need_data, уже реализован. Подробности и примеры JSON:
docs/ML_INTEGRATION.md

Запуск (из корня бэкенда; у бэкенда ASSISTANT_BACKEND=ml, EXPLAINER_BACKEND=ml и/или SCORER_BACKEND=ml):
    python tools/ml_file_worker_example.py --exchange-dir ml_exchange
В docker compose — сервис ml профиля ai: docker compose --profile ai up

Без модели воркер отвечает шаблонами (пометка «заглушка модели»). С OLLAMA_URL — пересказ решения
и ответы в чате пишет локальная модель с открытыми весами через Ollama (OLLAMA_MODEL); сеть
наружу при этом не нужна, данные — синтетические.
"""

import argparse
import contextlib
import json
import logging
import os
import sys
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("ml-worker")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:1.5b-instruct")


def generate(prompt: str, fallback: str) -> str:
    """Текст от локальной модели (Ollama) или fallback, если она не задана или не ответила."""
    if not OLLAMA_URL:
        return fallback
    body = json.dumps(
        {"model": OLLAMA_MODEL, "prompt": prompt, "stream": False, "options": {"temperature": 0.2}}
    ).encode()
    request = urllib.request.Request(
        f"{OLLAMA_URL}/api/generate", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())["response"].strip() or fallback
    except Exception:  # модель не поднята или ответила не так — отвечаем шаблоном
        log.warning("Ollama не ответила — ответ по шаблону:\n%s", traceback.format_exc(limit=1))
        return fallback


def wants(payload: dict, field: str) -> bool:
    """need_data: поле можно попросить (оно в available_data) и его ещё не выдали."""
    return field in payload.get("available_data", []) and field not in (payload.get("provided") or {})


def handle_chat(payload: dict) -> dict:
    """payload: {"messages": [{"role", "content"}], "context": {"user_name", "company", "strategy"},
    "available_data"?: [...], "provided"?: {...}}

    company — {"name", "legal_form", "activity", "annual_revenue", "finances", "recommended_strategy"}
    или null; strategy — стратегия, выбранная кнопкой на дашборде, или null.
    """
    last_message = payload["messages"][-1]["content"]
    # Пример need_data: про заявки модель не знает — просит их у бэкенда и отвечает по ним
    if "заявк" in last_message.lower() and wants(payload, "company.applications"):
        return {"need_data": ["company.applications"]}
    applications = (payload.get("provided") or {}).get("company.applications")
    if applications:
        lines = [f"{item['number']}: {item['status']}. {item['next_step']}" for item in applications[:3]]
        return {"content": "(заглушка модели) Ваши заявки:\n" + "\n".join(lines), "extracted": {}}

    context = payload["context"]
    company = context["company"]
    where = f" для компании {company['name']} ({company['activity']})" if company else ""
    strategy = f", выбрана стратегия {context['strategy']}" if context.get("strategy") else ""
    fallback = f"(заглушка модели) Получила ваш запрос{where}{strategy}: «{last_message}»."
    return {
        "content": generate(
            f"Ты — помощник банка для малого бизнеса. Ответь кратко по-русски: {last_message}", fallback
        ),
        "extracted": {"amount": None, "term_months": None, "purpose": None},
    }


def handle_score(payload: dict) -> dict:
    """payload: {"company": {...}, "loan": {...}, "products": [{"product_id", ...}]}"""
    return {
        "scores": [
            {"product_id": product["product_id"], "approval_probability": 0.5, "reasons": [], "warnings": []}
            for product in payload["products"]
        ]
    }


def handle_explain(payload: dict) -> dict:
    """payload: {"decision": {outcome, offer, reasons, hints, factors, ...}, "request": {...},
    "template": "шаблонный пересказ", "available_data": [...], "provided"?: {...}, "denied"?: [...]}

    Модель только пересказывает готовое решение: исход, суммы и ставки не меняет.
    """
    # Пример need_data: для отказа или встречного предложения полезна динамика выручки
    if payload["decision"]["outcome"] != "approved" and wants(payload, "company.finances"):
        return {"need_data": ["company.finances"]}
    template = payload["template"]
    finances = (payload.get("provided") or {}).get("company.finances") or []
    if len(finances) >= 2:
        first, last = finances[0]["revenue"], finances[-1]["revenue"]
        trend = "выросла" if last > first else "снизилась" if last < first else "не изменилась"
        template += f" За последние {len(finances)} мес. выручка {trend}."
    prompt = (
        "Перескажи решение банка для предпринимателя простыми словами, по-русски, 3–5 предложений. "
        "Не меняй исход, суммы, сроки и ставки и не добавляй фактов, которых нет в решении.\n"
        f"Решение: {json.dumps(payload['decision'], ensure_ascii=False)}\nЧерновик пересказа: {template}"
    )
    return {"text": generate(prompt, f"(заглушка модели) {template}")}


HANDLERS = {"chat": handle_chat, "score": handle_score, "explain": handle_explain}


def write_atomic(path: Path, data: dict) -> None:
    # Сначала .tmp, потом переименование: бэкенд никогда не увидит недописанный файл
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def process(request_path: Path, responses_dir: Path) -> None:
    request = json.loads(request_path.read_text(encoding="utf-8"))
    request_id, task = request["request_id"], request["task"]
    try:
        response = {"request_id": request_id, "status": "ok", "payload": HANDLERS[task](request["payload"])}
    except Exception as exc:
        log.error("ошибка на %s (%s):\n%s", task, request_id, traceback.format_exc())
        response = {"request_id": request_id, "status": "error", "error": f"{type(exc).__name__}: {exc}"}
    write_atomic(responses_dir / f"{request_id}.json", response)
    log.info("%s %s -> %s", task, request_id, response["status"])


HEARTBEAT = Path(tempfile.gettempdir()) / "ml-worker.alive"
HEARTBEAT_MAX_AGE = 120  # с; пульс старше — воркер модели завис


def beat(path: Path) -> None:
    """Пульс: воркер жив и разбирает запросы — для healthcheck в docker compose (--check)."""
    with contextlib.suppress(OSError):
        path.write_text(str(time.time()), encoding="utf-8")


def check(path: Path) -> int:
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        print(f"нет пульса ({path}): воркер модели не запущен")
        return 1
    print(
        f"воркер модели {'жив' if age <= HEARTBEAT_MAX_AGE else 'завис'}: последний проход {age:.0f} с назад"
    )
    return 0 if age <= HEARTBEAT_MAX_AGE else 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exchange-dir", type=Path, default=Path("ml_exchange"))
    parser.add_argument("--poll-interval", type=float, default=0.1)
    parser.add_argument("--heartbeat", type=Path, default=HEARTBEAT, help="файл пульса для проверки живости")
    parser.add_argument("--check", action="store_true", help="жив ли запущенный воркер: код выхода 0 или 1")
    args = parser.parse_args()
    if args.check:
        sys.exit(check(args.heartbeat))

    requests_dir = args.exchange_dir / "requests"
    responses_dir = args.exchange_dir / "responses"
    requests_dir.mkdir(parents=True, exist_ok=True)
    responses_dir.mkdir(parents=True, exist_ok=True)
    log.info(
        "жду запросы в %s%s",
        requests_dir.resolve(),
        f", модель {OLLAMA_MODEL} в {OLLAMA_URL}" if OLLAMA_URL else "",
    )

    done: set[str] = set()
    while True:
        beat(args.heartbeat)
        for request_path in sorted(requests_dir.glob("*.json")):
            if request_path.stem in done or (responses_dir / request_path.name).exists():
                continue
            beat(args.heartbeat)  # ответ модели бывает долгим — пульс и перед каждым запросом
            try:
                process(request_path, responses_dir)
            except OSError:
                continue  # бэкенд удалил запрос (таймаут) — пропускаем
            done.add(request_path.stem)
        time.sleep(args.poll_interval)


if __name__ == "__main__":
    main()
