"""Start an isolated official CLIProxyAPI binary on IPv4 loopback only.

Install the checksum-verified v8 binary separately; this launcher never downloads,
logs in, imports other providers, or changes the shared OmniRoute installation.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import time
from pathlib import Path

DEFAULT_STATE = Path.home() / ".cache/alfa-gemini-proxy"


def validate_config(path: Path) -> dict:
    config = json.loads(path.read_text(encoding="utf-8"))
    if (
        config.get("config-version") != 8
        or config.get("server", {}).get("host") != "127.0.0.1"
    ):
        raise ValueError("proxy must use v8 config bound to 127.0.0.1")
    port = config["server"].get("port")
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("invalid local proxy port")
    management = config.get("management", {})
    if (
        management.get("allow-remote") is not False
        or management.get("secret-key")
        or management.get("disable-control-panel") is not True
    ):
        raise ValueError("management API and panel must stay disabled")
    if config["server"].get("discovery", {}).get("enabled") is not False:
        raise ValueError("network discovery must stay disabled")
    keys = config.get("access", {}).get("api-keys", [])
    if len(keys) != 1 or not isinstance(keys[0], str) or len(keys[0]) < 24:
        raise ValueError("one generated client API key is required")
    auth_dir = Path(config.get("oauth", {}).get("auth-dir", ""))
    if auth_dir.resolve() != path.parent.resolve() / "auth":
        raise ValueError("use the isolated sibling auth directory")
    credentials = list(auth_dir.glob("*.json"))
    if len(credentials) != 1 or credentials[0].name != "antigravity-selected.json":
        raise ValueError("exactly one selected Antigravity auth file is required")
    auth = json.loads(credentials[0].read_text())
    if auth.get("type") != "antigravity" or not auth.get("refresh_token"):
        raise ValueError("selected Antigravity auth is invalid")
    proxy = config.get("requests", {}).get("proxy-url")
    if not proxy or auth.get("proxy_url") != proxy:
        raise ValueError("explicit per-account and global proxy must match")
    return config


def subprocess_environment() -> dict:
    # Do not inherit a different system proxy for OAuth refresh or auxiliary HTTP.
    environment = dict(os.environ)
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "MANAGEMENT_PASSWORD",
        "REMOTE_MANAGEMENT_PASSWORD",
    ):
        environment.pop(key, None)
    environment["NO_PROXY"] = "localhost,127.0.0.1,::1"
    environment["no_proxy"] = environment["NO_PROXY"]
    return environment


def start_proxy(state: Path, binary: Path) -> int:
    state = state.expanduser().resolve()
    binary = binary.expanduser().resolve()
    config_path = state / "config.yaml"
    config = validate_config(config_path)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("install a verified executable proxy binary first")
    # Never stop or attach to a different listener.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", config["server"]["port"]))
    pid_path = state / "proxy.pid"
    if pid_path.is_symlink():
        raise ValueError("refusing a symlink PID destination")
    log_path = state / "proxy.log"
    if log_path.is_symlink():
        raise ValueError("refusing a symlink log destination")
    descriptor = os.open(log_path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "ab") as log:
        process = subprocess.Popen(
            [str(binary), "-config", str(config_path)],
            cwd=state,
            env=subprocess_environment(),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    time.sleep(0.5)
    if process.poll() is not None:
        raise ValueError("proxy exited during startup; inspect the private log")
    descriptor = os.open(pid_path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(str(process.pid) + "\n")
    return process.pid


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--binary", type=Path)
    parser.add_argument(
        "--check", action="store_true", help="validate without starting any process"
    )
    args = parser.parse_args()
    state = args.state_dir.expanduser().resolve()
    try:
        config = validate_config(state / "config.yaml")
        if args.check:
            print("GOOGLE_PROXY_CONFIG_VALID")
        else:
            pid = start_proxy(state, args.binary or state / "bin/cli-proxy-api")
            print(
                json.dumps(
                    {
                        "pid": pid,
                        "base_url": f"http://127.0.0.1:{config['server']['port']}/v1",
                        "log_file": str(state / "proxy.log"),
                    }
                )
            )
    except (OSError, ValueError, TypeError, KeyError):
        parser.exit(
            1,
            "Google proxy startup failed: check isolated configuration, binary, port and private log.\n",
        )


if __name__ == "__main__":
    main()
