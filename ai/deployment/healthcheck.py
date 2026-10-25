"""Probe service liveness without loading classifier weights or calling providers."""

import json
from urllib.request import ProxyHandler, build_opener


def main():
    with build_opener(ProxyHandler({})).open(
        "http://127.0.0.1:8089/health", timeout=2
    ) as response:
        result = json.load(response)
    if result.get("status") != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
