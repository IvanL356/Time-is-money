"""Offline release fixtures for verified, isolated CLIProxyAPI installation."""

import hashlib
import importlib.util
import io
import json
import stat
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_installer():
    spec = importlib.util.spec_from_file_location(
        "install_google_proxy", ROOT / "scripts/install-google-proxy.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release_archive(path, entries):
    """Write real tar headers, including hostile link/path cases."""
    with tarfile.open(path, "w:gz") as archive:
        for name, contents, link in entries:
            member = tarfile.TarInfo(name)
            member.mode = 0o755
            if link is not None:
                member.type = tarfile.SYMTYPE
                member.linkname = link
                archive.addfile(member)
            else:
                member.size = len(contents)
                archive.addfile(member, io.BytesIO(contents))
    return path


def archive_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def installer():
    return load_installer()


@pytest.fixture
def release(tmp_path, installer, monkeypatch):
    archive = release_archive(
        tmp_path / "release.tar.gz",
        [
            ("LICENSE", b"license", None),
            ("cli-proxy-api", b"verified executable", None),
        ],
    )
    monkeypatch.setitem(installer.ASSETS, installer.asset_name(), archive_hash(archive))
    return archive


@pytest.mark.parametrize(
    "system,machine,suffix",
    [
        ("Darwin", "arm64", "darwin_aarch64"),
        ("Darwin", "x86_64", "darwin_amd64"),
        ("Linux", "aarch64", "linux_aarch64"),
        ("Linux", "amd64", "linux_amd64"),
    ],
)
def test_supported_release_platforms(installer, system, machine, suffix):
    assert (
        installer.asset_name(system, machine)
        == f"CLIProxyAPI_{installer.VERSION}_{suffix}.tar.gz"
    )


@pytest.mark.parametrize("system,machine", [("Windows", "AMD64"), ("Linux", "riscv64")])
def test_unsupported_platform_fails(installer, system, machine):
    with pytest.raises(ValueError, match="supported platforms"):
        installer.asset_name(system, machine)


def test_offline_verified_install_is_private_and_idempotent(
    installer, tmp_path, release
):
    state = tmp_path / "state"
    state.mkdir()
    config = state / "config.yaml"
    config.write_bytes(b"private existing config")
    auth = state / "auth"
    auth.mkdir()
    account = auth / "selected.json"
    account.write_bytes(b"private account")
    first = installer.install(state, archive=release)
    binary = Path(first["binary"])
    inode = binary.stat().st_ino
    assert first["status"] == "installed"
    assert binary.read_bytes() == b"verified executable"
    assert stat.S_IMODE(binary.stat().st_mode) == 0o700
    assert installer.install(state, archive=release)["status"] == "already_installed"
    assert binary.stat().st_ino == inode
    assert config.read_bytes() == b"private existing config"
    assert account.read_bytes() == b"private account"


def test_hash_mismatch_never_creates_executable(
    installer, tmp_path, release, monkeypatch
):
    monkeypatch.setitem(installer.ASSETS, installer.asset_name(), "0" * 64)
    with pytest.raises(ValueError, match="SHA256"):
        installer.install(tmp_path / "state", archive=release)
    assert not (tmp_path / "state/bin/cli-proxy-api").exists()


@pytest.mark.parametrize(
    "name,link",
    [
        ("../outside", None),
        ("/tmp/outside", None),
        ("..\\outside", None),
        ("cli-proxy-api", "/tmp/elsewhere"),
        ("license", "../outside"),
    ],
)
def test_unsafe_tar_members_are_rejected(installer, tmp_path, monkeypatch, name, link):
    archive = release_archive(
        tmp_path / "bad.tar.gz",
        [
            ("cli-proxy-api", b"binary", None),
            (name, b"bad", link),
        ],
    )
    monkeypatch.setitem(installer.ASSETS, installer.asset_name(), archive_hash(archive))
    with pytest.raises(ValueError, match="unsafe release archive member"):
        installer.install(tmp_path / "state", archive=archive)
    assert not (tmp_path / "state/bin/cli-proxy-api").exists()


def test_existing_unrelated_binary_is_preserved(installer, tmp_path, release):
    state = tmp_path / "state"
    destination = state / "bin/cli-proxy-api"
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"unrelated executable")
    destination.chmod(0o700)
    with pytest.raises(ValueError, match="unrelated"):
        installer.install(state, archive=release)
    assert destination.read_bytes() == b"unrelated executable"


def test_symlink_destination_is_preserved(installer, tmp_path, release):
    target = tmp_path / "existing"
    target.write_bytes(b"untouched")
    state = tmp_path / "state"
    (state / "bin").mkdir(parents=True)
    (state / "bin/cli-proxy-api").symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        installer.install(state, archive=release)
    assert target.read_bytes() == b"untouched"


def test_download_uses_explicit_private_proxy_without_process_arguments(
    installer, tmp_path, monkeypatch
):
    source = tmp_path / "discovery.json"
    proxy = "http://test-user:test-password@127.0.0.1:3456"
    source.write_text(json.dumps({"proxy_url": proxy}))
    monkeypatch.setenv("HTTPS_PROXY", "http://wrong-proxy:9999")
    captured = {}

    def run(command, **kwargs):
        captured.update(command=command, **kwargs)
        return type("Result", (), {"returncode": 0})()

    monkeypatch.setattr(installer.subprocess, "run", run)
    selected = installer.download_proxy(tmp_path, source)
    installer.download(
        "https://github.com/example/archive.tar.gz", tmp_path / "release", selected
    )
    assert proxy not in " ".join(captured["command"])
    assert proxy in captured["input"]
    assert not any(
        key.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}
        for key in captured["env"]
    )


def test_existing_runtime_proxy_is_used_without_export(installer, tmp_path):
    proxy = "socks5://localhost:1080"
    (tmp_path / "config.yaml").write_text(
        json.dumps({"requests": {"proxy-url": proxy}})
    )
    assert installer.download_proxy(tmp_path, None) == proxy


@pytest.mark.parametrize(
    "proxy",
    [
        "http://host",
        "file:///tmp/proxy",
        "http://host:123\nsecret",
        "http://host:123?token=secret",
    ],
)
def test_invalid_download_proxy_is_rejected(installer, tmp_path, proxy):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"proxy_url": proxy}))
    with pytest.raises(ValueError):
        installer.download_proxy(tmp_path, source)
