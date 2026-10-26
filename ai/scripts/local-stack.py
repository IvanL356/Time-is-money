#!/usr/bin/env python3
"""Build an isolated demo from pinned team branches, without changing them."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local-stack"
REVISIONS = {
    "backend_source": "e6ac9f3068426960cf3da1d3990c76765961156d",
    "backend_dependencies": "2f0ae4e279dbf9bab67e2f7f1d4178deb0ad10f8",
    "frontend": "b967e9920012e849774ee27c6783562c44f0dab3",
}
FONT_AWESOME_URL = "https://registry.npmjs.org/@fortawesome/fontawesome-free/-/fontawesome-free-7.0.1.tgz"
FONT_AWESOME_SHA512 = "RLmb9U6H2rJDnGxEqXxzy7ANPrQz7WK2/eTjdZqyU9uRU5W+FkAec9uU5gTYzFBH7aoXIw2WTJSCJR4KPlReQw=="


def vendor_icons(web: Path) -> None:
    """Keep the approved design's existing icons available without its CDN."""
    archive = STATE / "fontawesome-7.0.1.tgz"
    if not archive.exists():
        http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with http.open(FONT_AWESOME_URL, timeout=60) as response:
            content = response.read(8_000_001)
        if len(content) > 8_000_000:
            raise ValueError("Font Awesome archive too large")
        archive.write_bytes(content)
    content = archive.read_bytes()
    if (
        base64.b64encode(hashlib.sha512(content).digest()).decode()
        != FONT_AWESOME_SHA512
    ):
        raise ValueError("Font Awesome integrity mismatch")
    target = web / "vendor/fontawesome"
    with tarfile.open(fileobj=io.BytesIO(content)) as package:
        for member in package.getmembers():
            if member.isfile() and (
                member.name == "package/css/all.min.css"
                or member.name == "package/LICENSE.txt"
                or member.name.startswith("package/webfonts/")
            ):
                relative = Path(member.name).relative_to("package")
                if ".." in relative.parts:
                    raise ValueError("Invalid Font Awesome archive path")
                output = target / relative
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(package.extractfile(member).read())
    for html in web.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        html.write_text(
            text.replace(
                "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/7.0.1/css/all.min.css",
                "/vendor/fontawesome/css/all.min.css",
            ),
            encoding="utf-8",
            newline="\n",
        )


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def export(revision: str, paths: list[str], target: Path) -> None:
    archive = git("archive", revision, "--", *paths)
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(target, filter="data")


def prepare() -> Path:
    STATE.mkdir(exist_ok=True)
    for revision in REVISIONS.values():
        if subprocess.run(
            ["git", "-C", str(ROOT), "cat-file", "-e", f"{revision}^{{commit}}"],
            capture_output=True,
            check=False,
        ).returncode:
            subprocess.run(
                ["git", "-C", str(ROOT), "fetch", "origin", revision], check=True
            )
    fingerprint = hashlib.sha256(
        json.dumps(REVISIONS, sort_keys=True).encode()
    ).hexdigest()[:12]
    context = STATE / f"context-{fingerprint}"
    if not context.exists():
        temporary = Path(tempfile.mkdtemp(prefix="export-", dir=STATE))
        backend = temporary / "backend"
        web = temporary / "web"
        backend.mkdir()
        web.mkdir()
        export(
            REVISIONS["backend_source"], ["src", "migrations", "alembic.ini"], backend
        )
        # integration/requirements.txt contains an unresolved merge conflict.
        # Use the clean runtime dependency set from the pinned backend branch.
        (backend / "requirements.txt").write_bytes(
            git("show", f"{REVISIONS['backend_dependencies']}:requirements.txt")
        )
        (backend / "portal-backend.py").write_bytes(
            git("show", f"{REVISIONS['frontend']}:scripts/portal-backend.py")
        )
        export(
            REVISIONS["frontend"],
            [
                "index.html",
                "site1_cabinet.html",
                "site2_assistant.html",
                "unified-portal",
            ],
            web,
        )
        # Configure only the exported demo; the frontend branch stays untouched.
        for html in web.glob("*.html"):
            text = html.read_text(encoding="utf-8")
            html.write_text(
                text.replace(
                    "<head>", '<head><script src="/runtime-config.js"></script>', 1
                ),
                encoding="utf-8",
                newline="\n",
            )
        (web / "runtime-config.js").write_text(
            'localStorage.setItem("credit-assistant-settings", JSON.stringify({baseUrl: location.origin + "/api"}));\n',
            encoding="utf-8",
            newline="\n",
        )
        (temporary / "SOURCE_REVISIONS.json").write_text(
            json.dumps(
                {
                    **REVISIONS,
                    "dependency_note": "integration requirements has conflict markers; clean pinned backend requirements used",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        temporary.rename(context)
    manifest = context / "SOURCE_REVISIONS.json"
    if not manifest.exists() or any(
        json.loads(manifest.read_text(encoding="utf-8")).get(key) != value
        for key, value in REVISIONS.items()
    ):
        raise RuntimeError(f"Source manifest missing or mismatched: {manifest}")
    # Runtime files belong to this branch and can evolve independently of the exports.
    for name in ("backend.Dockerfile", "backend_app.py", "requirements-backend.lock"):
        shutil.copyfile(ROOT / "product_runtime" / name, context / "backend" / name)
    for name in ("web.Dockerfile", "nginx.conf"):
        shutil.copyfile(ROOT / "product_runtime" / name, context / "web" / name)
    vendor_icons(context / "web")
    env = STATE / "product.env"
    if not env.exists():
        descriptor = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
            output.write(
                f"CREDIT_PRODUCT_CONTEXT={context.as_posix()}\nJWT_SECRET={secrets.token_urlsafe(48)}\n"
            )
    else:
        # Source upgrades must not silently reuse an old build context or rotate the JWT.
        lines = [
            line
            for line in env.read_text(encoding="utf-8").splitlines()
            if not line.startswith("CREDIT_PRODUCT_CONTEXT=")
        ]
        env.write_text(
            f"CREDIT_PRODUCT_CONTEXT={context.as_posix()}\n" + "\n".join(lines) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        env.chmod(0o600)
    return context


def docker_environment(context: str | None) -> dict[str, str]:
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    if sys.platform == "win32":
        # Docker Desktop owns its named pipe, TLS and Compose plugin discovery.
        # Keep that configuration; the empty-config workaround below is for Mac.
        if context:
            env["DOCKER_CONTEXT"] = context
        return env
    selected = context or env.get("DOCKER_CONTEXT")
    if not selected and not env.get("DOCKER_HOST"):
        selected = subprocess.check_output(
            ["docker", "context", "show"], text=True, encoding="utf-8"
        ).strip()
    if selected:
        result = subprocess.check_output(
            ["docker", "context", "inspect", selected], text=True, encoding="utf-8"
        )
        env["DOCKER_HOST"] = json.loads(result)[0]["Endpoints"]["docker"]["Host"]
    env.pop("DOCKER_CONTEXT", None)
    # Public images need no desktop credential helper. Keep global Docker config intact.
    clean = STATE / "docker-config"
    clean.mkdir(parents=True, exist_ok=True)
    (clean / "config.json").write_text('{"auths":{}}\n', encoding="utf-8", newline="\n")
    env["DOCKER_CONFIG"] = str(clean)
    return env


def compose_command(env: dict[str, str]) -> list[str]:
    """Prefer the Desktop plugin; never accidentally choose legacy Compose v1."""
    candidates = [["docker", "compose"]]
    if shutil.which("docker-compose"):
        candidates.append(["docker-compose"])
    for command in candidates:
        result = subprocess.run(
            [*command, "version", "--short"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        version = re.search(r"(?:^|\s)v?(\d+)\.", result.stdout)
        if result.returncode == 0 and version and int(version[1]) >= 2:
            return command
    raise RuntimeError("Docker Compose v2 or newer is required; update Docker Desktop.")


def prepare_dialogue(env: dict[str, str], *, rebuild: bool) -> None:
    """Download verified weights once and prepare the pinned CPU inference image."""
    installer = [sys.executable, str(ROOT / "scripts/install-local-dialogue.py")]
    installed = json.loads(
        subprocess.check_output(installer, env=env, text=True, encoding="utf-8")
    )
    found = (
        subprocess.run(
            ["docker", "image", "inspect", installed["image"]],
            env=env,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )
    if rebuild or not found:
        subprocess.run([*installer, "--build"], env=env, check=True)
    path = STATE / "product.env"
    lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.startswith(("CREDIT_QWEN_MODEL_DIR=", "CREDIT_QWEN_IMAGE="))
    ]
    lines.extend(
        [
            "CREDIT_QWEN_MODEL_DIR=" + installed["model_dir"].replace("\\", "/"),
            "CREDIT_QWEN_IMAGE=" + installed["image"],
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    path.chmod(0o600)


def request(path: str, data: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:18080" + path, data=payload, headers=headers
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        return json.load(response)


def smoke() -> None:
    with urllib.request.urlopen("http://127.0.0.1:18089/health", timeout=10) as health:
        state = json.load(health)
    if state.get("chat_mode") == "strategies":
        # Synthetic snapshot checks the AI contract, not a live backend DB query.
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/verify-strategy-runtime.py")],
            check=True,
        )
        return
    with urllib.request.urlopen("http://127.0.0.1:18080/", timeout=10) as response:
        assert b"runtime-config.js" in response.read(), (
            "frontend runtime config missing"
        )
    session = request("/api/assistant/guest-session", {})
    token = session["access_token"]
    chat = request("/api/assistant/chats", {}, token)
    chat_id = chat["id"]
    partial = request(
        f"/api/assistant/chats/{chat_id}/messages",
        {
            "content": "Нужен кредит на закупку товара",
        },
        token,
    )["assistant_message"]
    assert (
        partial["content"].strip() and partial["payload"]["extracted"]["amount"] is None
    ), partial
    reply = request(
        f"/api/assistant/chats/{chat_id}/messages",
        {
            "content": "Нужен кредит 1 млн рублей на 12 месяцев на закупку товара. ИП, торговля, бизнесу 36 месяцев, выручка за год 20 млн рублей, без залога.",
        },
        token,
    )
    message = reply["assistant_message"]
    assert message["payload"]["agent"] == "ml_model", message
    assert message["payload"]["extracted"] == {
        "amount": 1000000,
        "term_months": 12,
        "purpose": "working_capital",
    }, message
    assert "каталоге" in message["content"], message
    # Test a real backend profile and its recommendation scorer as well as a guest.
    companies = request("/api/companies", token=token)
    assert companies, "synthetic companies not seeded"
    company = companies[0]
    profile_chat = request("/api/assistant/chats", {"company_id": company["id"]}, token)
    profile_reply = request(
        f"/api/assistant/chats/{profile_chat['id']}/messages",
        {
            "content": "Нужен 1 млн рублей на закупку товара на 12 месяцев. Бизнесу 36 месяцев, без залога.",
        },
        token,
    )["assistant_message"]
    assert profile_reply["payload"]["extracted"]["purpose"] == "working_capital", (
        profile_reply
    )
    recommendations = profile_reply["payload"]["recommendations"]
    assert recommendations["items"], recommendations
    health = urllib.request.urlopen("http://127.0.0.1:18089/health", timeout=10)
    state = json.load(health)
    assert state["dialogue_backend"] == "local", state
    assert state["backend"] == "transformer", state
    assert state.get("question_model") == "qwen2.5-1.5b-instruct-q4_k_m", state
    print(
        json.dumps(
            {
                "chat_id": chat_id,
                "response": reply,
                "profile_response": profile_reply,
                "ai_health": state,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "up", "down", "smoke"))
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--docker-context")
    args = parser.parse_args()
    if args.action == "smoke":
        smoke()
        return
    context = prepare()
    print(f"Pinned product sources: {context / 'SOURCE_REVISIONS.json'}", flush=True)
    if args.action == "prepare":
        return
    env = docker_environment(args.docker_context)
    if args.action == "up":
        prepare_dialogue(env, rebuild=args.build)
    command = compose_command(env)
    command += [
        "--env-file",
        str(STATE / "product.env"),
        "-f",
        str(ROOT / "compose.product.yaml"),
    ]
    command += [args.action]
    if args.action == "up":
        command += ["-d", "--wait", "--wait-timeout", "180"]
        if args.build:
            command.append("--build")
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    if args.action == "up":
        print(
            "Website: http://127.0.0.1:18080/\nAI tester: http://127.0.0.1:18089/",
            flush=True,
        )


if __name__ == "__main__":
    main()
