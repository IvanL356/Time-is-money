"""The exported demo must preserve source isolation and working configuration."""

import base64
import hashlib
import importlib.util
import io
import json
import subprocess
import tarfile
from pathlib import Path

import pytest


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts/local-stack.py"
    spec = importlib.util.spec_from_file_location("local_stack", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    repository = tmp_path / "repo with spaces"
    repository.mkdir()
    for name in ("src", "migrations", "unified-portal", "scripts", "product_runtime"):
        (repository / name).mkdir()
    for name in ("src/example.py", "migrations/example.py", "alembic.ini"):
        (repository / name).write_text("# clean source\n")
    for name in ("index.html", "site1_cabinet.html", "site2_assistant.html"):
        (repository / name).write_text("<html><head></head><body>demo</body></html>")
    (repository / "unified-portal/app.js").write_text("// app\n")
    (repository / "requirements.txt").write_text("fastapi==0.142.2\n")
    (repository / "scripts/portal-backend.py").write_text("app = None\n")
    for name in (
        "backend.Dockerfile",
        "backend_app.py",
        "requirements-backend.lock",
        "web.Dockerfile",
        "nginx.conf",
    ):
        (repository / "product_runtime" / name).write_text("runtime\n")
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True
    ).strip()
    # Neither private credentials nor uncommitted edits may enter the exported sources.
    (repository / ".env").write_text("PRIVATE_SENTINEL=secret\n")
    (repository / "src/example.py").write_text("uncommitted local edits\n")
    monkeypatch.setattr(module, "ROOT", repository)
    monkeypatch.setattr(module, "STATE", repository / ".local-stack")
    monkeypatch.setattr(module, "REVISIONS", dict.fromkeys(module.REVISIONS, revision))
    module.real_vendor_icons = module.vendor_icons
    monkeypatch.setattr(module, "vendor_icons", lambda web: None)
    return module


def test_export_uses_commits_preserves_checkout_and_secret(launcher):
    context = launcher.prepare()
    assert (context / "backend/src/example.py").read_text() == "# clean source\n"
    assert (launcher.ROOT / "src/example.py").read_text() == "uncommitted local edits\n"
    assert not list(context.rglob(".env"))
    assert "runtime-config.js" in (context / "web/index.html").read_text()
    assert 'location.origin + "/api"' in (context / "web/runtime-config.js").read_text()
    assert (
        json.loads((context / "SOURCE_REVISIONS.json").read_text())["frontend"]
        == launcher.REVISIONS["frontend"]
    )
    env = launcher.STATE / "product.env"
    before = env.read_text()
    assert env.stat().st_mode & 0o777 == 0o600
    assert launcher.prepare() == context
    assert env.read_text() == before


def test_export_refuses_unmarked_context(launcher):
    context = launcher.prepare()
    (context / "SOURCE_REVISIONS.json").unlink()
    with pytest.raises(RuntimeError, match="manifest"):
        launcher.prepare()


def test_icons_require_integrity_and_preserve_license(launcher, monkeypatch):
    launcher.STATE.mkdir()
    archive = launcher.STATE / "fontawesome-7.0.1.tgz"
    archive.write_bytes(b"corrupt cached package")
    web = launcher.STATE / "web"
    web.mkdir()
    with pytest.raises(ValueError, match="integrity"):
        launcher.real_vendor_icons(web)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as package:
        for name in (
            "css/all.min.css",
            "webfonts/example.woff2",
            "LICENSE.txt",
            "js/unused.js",
        ):
            info = tarfile.TarInfo("package/" + name)
            data = name.encode()
            info.size = len(data)
            package.addfile(info, io.BytesIO(data))
    archive.write_bytes(buffer.getvalue())
    monkeypatch.setattr(
        launcher,
        "FONT_AWESOME_SHA512",
        base64.b64encode(hashlib.sha512(buffer.getvalue()).digest()).decode(),
    )
    (web / "index.html").write_text(
        "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/7.0.1/css/all.min.css"
    )
    launcher.real_vendor_icons(web)
    assert (web / "vendor/fontawesome/LICENSE.txt").read_text() == "LICENSE.txt"
    assert (web / "vendor/fontawesome/webfonts/example.woff2").exists()
    assert not (web / "vendor/fontawesome/js/unused.js").exists()
    assert (web / "index.html").read_text() == "/vendor/fontawesome/css/all.min.css"


def test_product_ai_cannot_route_to_external_network():
    yaml = pytest.importorskip("yaml")
    root = Path(__file__).resolve().parents[1]
    compose = yaml.safe_load((root / "compose.product.yaml").read_text())
    assert compose["services"]["ai"]["networks"] == ["product"]
    assert compose["services"]["backend"]["networks"] == ["product"]
    assert compose["networks"]["product"]["internal"] is True
    assert "ingress" in compose["services"]["web"]["networks"]
    assert all(
        port.startswith("127.0.0.1:") for port in compose["services"]["web"]["ports"]
    )
    assert "ports" not in compose["services"]["ai"]
