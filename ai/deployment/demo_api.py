"""Read-only synthetic catalogue/profile fixture, never a real bank integration."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FIXTURES = json.loads(Path(__file__).with_name("demo_data.json").read_text())


def lookup(path: str, query: dict[str, list[str]], authorization: str = ""):
    if path == "/health":
        return 200, {"status": "ok", "source": "synthetic_demo", "read_only": True}
    if path == "/credits/products":
        products = FIXTURES["products"]
        for name in ("product_type", "purpose", "amount"):
            if name not in query:
                continue
            value = query[name][0]
            if name == "purpose":
                products = [p for p in products if value in p["purposes"]]
            elif name == "product_type":
                products = [p for p in products if p["product_type"] == value]
            else:
                try:
                    amount = int(value)
                except ValueError:
                    return 422, {"detail": "invalid amount"}
                products = [
                    p for p in products if p["min_amount"] <= amount <= p["max_amount"]
                ]
        return 200, products
    if path.startswith("/companies/"):
        if authorization != "Bearer demo-profile-token-not-production":
            return 401, {"detail": "demo profile token required"}
        company_id = FIXTURES["company"]["id"]
        if path == f"/companies/{company_id}":
            return 200, FIXTURES["company"]
        if path == f"/companies/{company_id}/finances":
            return 200, FIXTURES["finances"]
    return 404, {"detail": "synthetic fixture not found"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        status, value = lookup(
            url.path, parse_qs(url.query), self.headers.get("Authorization", "")
        )
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Demo-Data", "synthetic-not-bank-tariffs")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        # Avoid logging profile IDs, caller text or credentials.
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(
        ("0.0.0.0", int(os.getenv("DEMO_PORT", "8099"))), Handler
    ).serve_forever()
