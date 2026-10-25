"""Offline checks for isolated credentials, transport selection and safe startup."""

import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), ROOT / "scripts" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


importer = load_script("import-google-account")
launcher = load_script("start-google-proxy")


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "discovery.json"
    path.write_text(
        json.dumps(
            {
                "provider": "antigravity",
                "access_token": "offline-access-token",
                "refresh_token": "offline-refresh-token",
                "email": "offline@example.test",
                "project_id": "offline-project",
                "expired": "2026-10-17T16:43:00Z",
                "proxy_url": "https://name:password@proxy.example.test:443",
                "provider_specific_data": {"clientProfile": "ide"},
            }
        )
    )
    return path


def test_single_account_import_is_private_and_preserves_source(source, tmp_path):
    before = source.read_bytes()
    state = tmp_path / "isolated"
    result = importer.import_account(source, state)
    assert source.read_bytes() == before
    auth = json.loads(Path(result["auth_file"]).read_text())
    config = launcher.validate_config(Path(result["config_file"]))
    assert auth["type"] == "antigravity"
    assert auth["refresh_token"] == "offline-refresh-token"
    assert auth["proxy_url"] == config["requests"]["proxy-url"]
    assert config["server"]["host"] == "127.0.0.1"
    assert config["management"]["secret-key"] == ""
    assert list((state / "auth").glob("*.json")) == [
        state / "auth/antigravity-selected.json"
    ]
    for path in [
        state / "config.yaml",
        state / "api-key.txt",
        Path(result["auth_file"]),
    ]:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_reimport_is_explicit_and_reuses_local_key(source, tmp_path):
    state = tmp_path / "isolated"
    importer.import_account(source, state)
    key = (state / "api-key.txt").read_text()
    with pytest.raises(ValueError, match="already exists"):
        importer.import_account(source, state)
    importer.import_account(source, state, replace=True)
    assert (state / "api-key.txt").read_text() == key


def test_refuses_other_accounts(source, tmp_path):
    state = tmp_path / "isolated"
    (state / "auth").mkdir(parents=True)
    (state / "auth/other.json").write_text("{}")
    with pytest.raises(ValueError, match="another account"):
        importer.import_account(source, state)


@pytest.mark.parametrize(
    "changes",
    [
        {"provider": "codex"},
        {"provider": "agy"},
        {"provider_specific_data": {"clientProfile": "cli"}},
        {"refresh_token": ""},
        {"project_id": ""},
        {"proxy_url": "direct"},
        {"proxy_url": "https://proxy.example.test:invalid"},
        {"expired": "not-a-date"},
    ],
)
def test_rejects_wrong_profile_or_invalid_credentials(source, changes):
    payload = json.loads(source.read_text())
    payload.update(changes)
    with pytest.raises(ValueError):
        importer.account_auth(payload)


def test_launcher_refuses_public_listener_and_management(source, tmp_path):
    state = tmp_path / "isolated"
    result = importer.import_account(source, state)
    path = Path(result["config_file"])
    original = json.loads(path.read_text())
    for section, key, value in [
        ("server", "host", "0.0.0.0"),
        ("management", "secret-key", "enabled"),
        ("management", "allow-remote", True),
    ]:
        config = json.loads(json.dumps(original))
        config[section][key] = value
        path.write_text(json.dumps(config))
        with pytest.raises(ValueError):
            launcher.validate_config(path)


def test_launcher_refuses_proxy_mismatch(source, tmp_path):
    state = tmp_path / "isolated"
    result = importer.import_account(source, state)
    path = Path(result["config_file"])
    config = json.loads(path.read_text())
    config["requests"]["proxy-url"] = "https://different.example.test:443"
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="must match"):
        launcher.validate_config(path)


def test_launcher_removes_inherited_proxy_and_management_override(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "https://unrelated.example.test:443")
    monkeypatch.setenv("ALL_PROXY", "socks5://unrelated.example.test:1080")
    monkeypatch.setenv("MANAGEMENT_PASSWORD", "offline-management")
    environment = launcher.subprocess_environment()
    assert "HTTPS_PROXY" not in environment
    assert "ALL_PROXY" not in environment
    assert "MANAGEMENT_PASSWORD" not in environment
    assert environment["NO_PROXY"] == "localhost,127.0.0.1,::1"
    assert os.environ["HTTPS_PROXY"] == "https://unrelated.example.test:443"
