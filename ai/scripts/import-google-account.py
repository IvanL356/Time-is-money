"""Import one private OmniRoute export into an isolated CLIProxyAPI v8 store.

No OmniRoute writes or network calls. Official format references:
https://github.com/router-for-me/CLIProxyAPI/blob/v8.0.32/sdk/auth/antigravity.go
https://github.com/router-for-me/CLIProxyAPI/blob/v8.0.32/config.example.yaml
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_STATE = Path.home() / ".cache/alfa-gemini-proxy"


def private_write(path: Path, content: str) -> None:
    """Atomically write an owner-only file without following a destination symlink."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError("refusing a symlink destination")
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def account_auth(source: dict, now: datetime | None = None) -> dict:
    if source.get("provider") not in {"agy", "antigravity"}:
        raise ValueError("export must contain one Antigravity account")
    profile = source.get("provider_specific_data", {}).get("clientProfile")
    if profile == "cli" or source.get("provider") == "agy":
        raise ValueError(
            "CLI OAuth tokens cannot use the Antigravity IDE refresh client"
        )
    required = (
        "access_token",
        "refresh_token",
        "email",
        "project_id",
        "expired",
        "proxy_url",
    )
    if any(
        not isinstance(source.get(key), str) or not source[key].strip()
        for key in required
    ):
        raise ValueError("export is missing required credential or proxy fields")
    proxy = urlsplit(source["proxy_url"])
    try:
        valid_proxy = (
            proxy.scheme in {"http", "https", "socks5"}
            and bool(proxy.hostname)
            and bool(proxy.port)
        )
    except ValueError:
        valid_proxy = False
    if not valid_proxy or proxy.query or proxy.fragment:
        raise ValueError(
            "export needs a valid explicit HTTP, HTTPS or SOCKS5 proxy URL"
        )
    try:
        expiry = datetime.fromisoformat(source["expired"])
        if expiry.tzinfo is None:
            raise ValueError
    except ValueError:
        raise ValueError("credential expiry must be an RFC3339 timestamp") from None
    now = now or datetime.now(UTC)
    # Expired access tokens remain refreshable through the preserved refresh token.
    # Do not invent a fresh expiry; the official proxy must refresh it itself.
    return {
        "type": "antigravity",
        "access_token": source["access_token"],
        "refresh_token": source["refresh_token"],
        "email": source["email"],
        "project_id": source["project_id"],
        "expired": expiry.isoformat(),
        "expires_in": max(0, int((expiry - now).total_seconds())),
        "timestamp": int(now.timestamp() * 1000),
        "proxy_url": source["proxy_url"],
    }


def proxy_config(state: Path, api_key: str, proxy_url: str, port: int) -> dict:
    if not 1024 <= port <= 65535:
        raise ValueError("port must be between 1024 and 65535")
    return {
        "config-version": 8,
        "server": {"host": "127.0.0.1", "port": port, "discovery": {"enabled": False}},
        "management": {
            "allow-remote": False,
            "secret-key": "",
            "disable-control-panel": True,
        },
        "access": {"api-keys": [api_key]},
        "oauth": {"auth-dir": str(state / "auth")},
        "requests": {"proxy-url": proxy_url},
        "routing": {"strategy": "fill-first"},
        "observability": {
            "logs": {"debug": False, "logging-to-file": False, "request-log": False},
            "usage": {"usage-statistics-enabled": False},
        },
    }


def import_account(
    source_path: Path, state: Path, port: int = 8317, replace: bool = False
) -> dict:
    source = json.loads(source_path.read_text(encoding="utf-8"))
    auth = account_auth(source)
    state = state.expanduser().resolve()
    auth_dir = state / "auth"
    auth_path = auth_dir / "antigravity-selected.json"
    existing = list(auth_dir.glob("*.json")) if auth_dir.exists() else []
    if any(path.name != auth_path.name for path in existing):
        raise ValueError("isolated auth directory contains another account")
    if auth_path.exists() and not replace:
        raise ValueError(
            "selected auth already exists; use --replace only for an intentional reimport"
        )
    key_path = state / "api-key.txt"
    if key_path.is_symlink():
        raise ValueError("refusing a symlink API key")
    api_key = (
        key_path.read_text().strip() if key_path.exists() else secrets.token_urlsafe(36)
    )
    if len(api_key) < 24 or any(char.isspace() for char in api_key):
        raise ValueError(
            "local API key must have at least 24 non-whitespace characters"
        )
    config = proxy_config(state, api_key, auth["proxy_url"], port)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    auth_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(state, 0o700)
    os.chmod(auth_dir, 0o700)
    private_write(auth_path, json.dumps(auth, ensure_ascii=False, indent=2) + "\n")
    private_write(key_path, api_key + "\n")
    # JSON is valid YAML; avoid a separate YAML serializer dependency.
    private_write(
        state / "config.yaml", json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    )
    return {
        "auth_file": str(auth_path),
        "config_file": str(state / "config.yaml"),
        "base_url": f"http://127.0.0.1:{port}/v1",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="private single-account discovery JSON",
    )
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--port", type=int, default=8317)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    try:
        result = import_account(args.source, args.state_dir, args.port, args.replace)
    except (OSError, ValueError, TypeError):
        parser.exit(
            1,
            "Google account import failed: check private input, destination permissions and existing auth files.\n",
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
