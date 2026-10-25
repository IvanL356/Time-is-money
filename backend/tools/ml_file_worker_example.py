"""Эталонный воркер модели для файлового обмена с бэкендом (только стандартная библиотека).

Для ML-команды: замените handle_chat / handle_score вызовом своей модели — протокол
обмена уже реализован. Подробности и примеры JSON: docs/ML_INTEGRATION.md

Запуск (из корня backendRFM, бэкенд с ASSISTANT_BACKEND=ml и/или SCORER_BACKEND=ml):
    python tools/ml_file_worker_example.py --exchange-dir ml_exchange
"""

import argparse
import json
import logging
import time
import traceback
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("ml-worker")


def handle_chat(payload: dict) -> dict:
    """payload: {"messages": [{"role", "content"}], "context": {"company", "strategy"}}

    company — {"name", "legal_form", "activity", "business_age_months", "annual_revenue",
    "business_size", "finances", "recommended_strategy"} или null; strategy — стратегия,
    выбранная кнопкой на дашборде, или null. Настоящая сторона модели — сервис ai/ (ML_TRANSPORT=http).
    """
    last_message = payload["messages"][-1]["content"]
    context = payload["context"]
    company = context["company"]
    where = f" для компании {company['name']} ({company['activity']})" if company else ""
    strategy = f", выбрана стратегия {context['strategy']}" if context.get("strategy") else ""
    return {
        "content": f"(заглушка модели) Получила ваш запрос{where}{strategy}: «{last_message}».",
        "extracted": {"amount": None, "term_months": None, "purpose": None, "has_collateral": None},
        "stage": "collecting",
        "missing_fields": ["goal", "amount", "term_months"],
    }


def handle_score(payload: dict) -> dict:
    """payload: {"company": {...}, "loan": {...}, "products": [{"product_id", ...}]}"""
    return {
        "scores": [
            {"product_id": product["product_id"], "approval_probability": 0.5, "reasons": [], "warnings": []}
            for product in payload["products"]
        ]
    }


HANDLERS = {"chat": handle_chat, "score": handle_score}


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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exchange-dir", type=Path, default=Path("ml_exchange"))
    parser.add_argument("--poll-interval", type=float, default=0.1)
    args = parser.parse_args()

    requests_dir = args.exchange_dir / "requests"
    responses_dir = args.exchange_dir / "responses"
    requests_dir.mkdir(parents=True, exist_ok=True)
    responses_dir.mkdir(parents=True, exist_ok=True)
    log.info("жду запросы в %s", requests_dir.resolve())

    done: set[str] = set()
    while True:
        for request_path in sorted(requests_dir.glob("*.json")):
            if request_path.stem in done or (responses_dir / request_path.name).exists():
                continue
            try:
                process(request_path, responses_dir)
            except OSError:
                continue  # бэкенд удалил запрос (таймаут) — пропускаем
            done.add(request_path.stem)
        time.sleep(args.poll_interval)


if __name__ == "__main__":
    main()
