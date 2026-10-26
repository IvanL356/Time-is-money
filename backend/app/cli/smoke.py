"""Проверка живого стенда: шесть сценариев кейса через HTTP API — как их пройдёт жюри.

    docker compose exec api python -m app.cli.smoke             # в контейнере API
    python -m app.cli.smoke --base-url http://127.0.0.1:8000     # с машины, где запущен стенд
    python -m app.cli.smoke --wait-s6 0                          # не ждать повторов источника в S6

Создаёт новые заявки от тестовых учётных записей (docs/TEST_DATA.md) и проверяет исходы:
S1 — предодобрение, принятие, подпись, выдача; S2 — встречное предложение и пересказ решения;
S3 — уточнения; S4 — ручная проверка и решение менеджера; S5 — отказ с причинами; S6 — источник
недоступен: повторы воркера и передача менеджеру. В конце — целостность журнала аудита.
Код выхода 1, если что-то не сошлось.
"""

import argparse
import sys
import time
from collections.abc import Callable

import httpx

from app.cli.seed import demo_settings
from synthetic.specs import SCENARIO_SPECS, TEST_DOMAIN

SPECS = {spec.scenario.number: spec for spec in SCENARIO_SPECS}


class Stand:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.results: list[tuple[str, bool, str]] = []

    def wait_ready(self, seconds: float = 120) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{self.base_url}/ready", timeout=5).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
        sys.exit(f"Стенд {self.base_url} не готов: /ready не ответил за {seconds:.0f} с")

    def login(self, name: str) -> httpx.Client:
        client = httpx.Client(base_url=f"{self.base_url}/api/v1", timeout=150)
        resp = client.post(
            "/auth/login",
            data={"username": f"{name}@{TEST_DOMAIN}", "password": demo_settings.DEMO_USER_PASSWORD},
        )
        if resp.status_code != 200:
            sys.exit(
                f"Вход {name}@{TEST_DOMAIN} не удался ({resp.status_code}): нет демо-данных? SEED_DEMO=true"
            )
        client.headers["Authorization"] = f"Bearer {resp.json()['access_token']}"
        return client

    def check(self, name: str, ok: bool, details: str) -> bool:
        self.results.append((name, ok, details))
        print(f"{'✓' if ok else '✗'} {name}: {details}", flush=True)
        return ok


def submit(owner: httpx.Client, companies: dict[str, str], number: int) -> dict:
    request = SPECS[number].scenario.request
    data = {
        "product_slug": request.product_slug,
        "amount": request.amount,
        "term_months": request.term_months,
        "purpose": request.purpose,
        "has_collateral": request.has_collateral,
    }
    draft = owner.post(f"/companies/{companies[SPECS[number].name]}/applications", json=data).json()
    return owner.post(f"/applications/{draft['id']}/submit").json()


def wait_for(get: Callable[[], dict], status: str, seconds: float) -> dict:
    deadline = time.monotonic() + seconds
    body = get()
    while body["status"]["code"] != status and time.monotonic() < deadline:
        time.sleep(2)
        body = get()
    return body


def run(base_url: str, wait_s6: float) -> bool:
    stand = Stand(base_url)
    stand.wait_ready()
    owner, manager, analyst = stand.login("owner"), stand.login("manager"), stand.login("analyst")
    companies = {company["name"]: company["id"] for company in owner.get("/companies").json()}

    s1 = submit(owner, companies, 1)
    if stand.check("S1 предодобрение", s1["status"]["code"] == "pre_approved", s1["status"]["title"]):
        body = owner.post(f"/applications/{s1['id']}/accept").json()
        hashes = [doc["sha256"] for doc in body["documents"] if doc["origin"] == "bank"]
        body = owner.post(f"/applications/{s1['id']}/sign", json={"document_hashes": hashes}).json()
        stand.check(
            "S1 принятие, подпись, выдача",
            body["status"]["code"] == "disbursed",
            body["history"][-1]["comment"],
        )

    s2 = submit(owner, companies, 2)
    offer = (s2.get("decision") or {}).get("offer") or {}
    stand.check(
        "S2 встречное предложение",
        s2["status"]["code"] == "pre_approved_with_changes",
        "; ".join(offer.get("changes", [])) or s2["status"]["title"],
    )
    explanation = owner.get(f"/applications/{s2['id']}/decision/explanation").json()
    stand.check(
        "S2 пересказ решения", bool(explanation.get("text")), f"источник: {explanation.get('source')}"
    )

    s3 = submit(owner, companies, 3)
    items = [item["message"] for item in (s3.get("info_request") or {}).get("items", [])]
    stand.check("S3 нужны уточнения", s3["status"]["code"] == "needs_info", "; ".join(items))

    s4 = submit(owner, companies, 4)
    if stand.check("S4 ручная проверка", s4["status"]["code"] == "manual_review", s4["status"]["title"]):
        bank_url = f"/bank/applications/{s4['id']}"
        manager.post(f"{bank_url}/take")
        decision = {
            "outcome": "approve_with_changes",
            "comment": "Одобряем меньшую сумму: долг в БКИ выше заявленного",
            "offer": {"amount": 4_000_000},
        }
        body = manager.post(f"{bank_url}/decision", json=decision).json()
        stand.check(
            "S4 решение менеджера", body["status"]["code"] == "pre_approved_with_changes", decision["comment"]
        )

    s5 = submit(owner, companies, 5)
    reasons = [reason["text"] for reason in (s5.get("decision") or {}).get("reasons", [])]
    stand.check("S5 отказ с причинами", s5["status"]["code"] == "rejected", "; ".join(reasons))

    s6 = submit(owner, companies, 6)
    stand.check("S6 ждём ответа источника", s6["status"]["code"] == "waiting_external", s6["status"]["title"])
    if wait_s6 > 0:
        body = wait_for(lambda: owner.get(f"/applications/{s6['id']}").json(), "manual_review", wait_s6)
        stand.check(
            "S6 повторы воркера → менеджер",
            body["status"]["code"] == "manual_review",
            f"{body['status']['title']} (ждали до {wait_s6:.0f} с)",
        )

    check = analyst.get("/bank/audit/verify").json()
    stand.check("Журнал аудита цел", check["intact"], f"проверено записей: {check['checked']}")

    failed = [name for name, ok, _ in stand.results if not ok]
    print(f"\nИтого: {len(stand.results) - len(failed)} из {len(stand.results)} проверок пройдено")
    return not failed


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка живого стенда по шести сценариям кейса")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="адрес API (без /api/v1)")
    parser.add_argument(
        "--wait-s6",
        type=float,
        default=180,
        help="сколько ждать, пока воркер передаст S6 менеджеру, с; 0 — не ждать",
    )
    args = parser.parse_args()
    sys.exit(0 if run(args.base_url, args.wait_s6) else 1)


if __name__ == "__main__":
    main()
