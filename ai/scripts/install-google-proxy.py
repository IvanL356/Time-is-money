"""Install the pinned official CLIProxyAPI release without importing credentials.

macOS/Linux, ARM64/x86-64. A private account export or existing generated config
supplies the download proxy; neither file is changed. Offline archives are also
supported. Release hashes are pinned here rather than trusted from the download.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

VERSION = "8.0.32"
RELEASE_URL = (
    f"https://github.com/router-for-me/CLIProxyAPI/releases/download/v{VERSION}"
)
DEFAULT_STATE = Path.home() / ".cache/alfa-gemini-proxy"
# Official v8.0.32 checksums.txt, independently verified before publication.
ASSETS = {
    "CLIProxyAPI_8.0.32_darwin_aarch64.tar.gz": "48fe6a391a01e730ee6ebe3f1609ff92578a97a7a9a44579013ca8f3a6d58d51",
    "CLIProxyAPI_8.0.32_darwin_amd64.tar.gz": "c327f421d995692f6590a752abd449db5e71df61803b7041e4d3bd59cd1e1bd8",
    "CLIProxyAPI_8.0.32_linux_aarch64.tar.gz": "76aac452dd224490ea5ea1ea0224199d7a410f14ef39a087b81893d15c62f363",
    "CLIProxyAPI_8.0.32_linux_amd64.tar.gz": "082a4a38d9470c070ac85ab2d9c4a2aa51f9a7ee19831c3b811e26fe5b7480a7",
}
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_BINARY_BYTES = 200 * 1024 * 1024


def asset_name(system: str | None = None, machine: str | None = None) -> str:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    architecture = {
        "arm64": "aarch64",
        "aarch64": "aarch64",
        "x86_64": "amd64",
        "amd64": "amd64",
    }.get(machine)
    name = f"CLIProxyAPI_{VERSION}_{system}_{architecture}.tar.gz"
    if name not in ASSETS:
        raise ValueError("supported platforms: macOS/Linux ARM64 or x86-64")
    return name


def download_proxy(state: Path, source: Path | None) -> str | None:
    if source is not None:
        proxy = json.loads(source.expanduser().read_text())["proxy_url"]
    elif (state / "config.yaml").exists():
        # import-google-account.py writes JSON-valid YAML.
        proxy = json.loads((state / "config.yaml").read_text())["requests"]["proxy-url"]
    else:
        return None  # GitHub downloads only; Google traffic uses the runtime config.
    if not isinstance(proxy, str) or any(char in proxy for char in "\r\n\x00"):
        raise ValueError("invalid private download proxy")
    parsed = urlsplit(proxy)
    if (
        parsed.scheme not in {"http", "https", "socks5"}
        or not parsed.hostname
        or not parsed.port
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("invalid private download proxy")
    return proxy


def download(url: str, destination: Path, proxy: str | None) -> None:
    """Keep authenticated proxy URLs out of process arguments and error output."""
    environment = dict(os.environ)
    for key in list(environment):
        if key.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
            environment.pop(key)
    config = f"url = {json.dumps(url)}\noutput = {json.dumps(str(destination))}\n"
    if proxy is not None:
        config += f"proxy = {json.dumps(proxy)}\n"
    result = subprocess.run(
        [
            "curl",
            "--disable",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "10",
            "--max-time",
            "120",
            "--max-filesize",
            str(MAX_ARCHIVE_BYTES),
            "--config",
            "-",
        ],
        input=config,
        text=True,
        capture_output=True,
        env=environment,
        timeout=130,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            "official release download failed; check network and configured proxy"
        )


def verified_binary(archive: Path, asset: str) -> bytes:
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("release archive is too large")
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != ASSETS[asset]:
        raise ValueError("release archive SHA256 does not match the pinned checksum")
    with tarfile.open(archive, "r:gz") as release:
        binary = None
        for count, member in enumerate(release):
            path = PurePosixPath(member.name)
            if (
                count >= 100
                or path.is_absolute()
                or ".." in path.parts
                or "\\" in member.name
                or member.issym()
                or member.islnk()
            ):
                raise ValueError("unsafe release archive member")
            if member.name != "cli-proxy-api":
                continue
            if (
                binary is not None
                or not member.isfile()
                or not 0 < member.size <= MAX_BINARY_BYTES
            ):
                raise ValueError("invalid release executable")
            stream = release.extractfile(member)
            if stream is None:
                raise ValueError("release executable is missing")
            with stream:
                binary = stream.read(MAX_BINARY_BYTES + 1)
            if len(binary) != member.size:
                raise ValueError("release executable size mismatch")
    if binary is None:
        raise ValueError("release executable is missing")
    return binary


def install(
    state: Path, archive: Path | None = None, source: Path | None = None
) -> dict:
    state = state.expanduser().absolute()
    binary_dir = state / "bin"
    destination = binary_dir / "cli-proxy-api"
    if any(path.is_symlink() for path in (state, binary_dir, destination)):
        raise ValueError("refusing a symlink installation destination")
    asset = asset_name()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix=".install-", dir=state) as temporary:
        if archive is None:
            archive = Path(temporary) / asset
            download(f"{RELEASE_URL}/{asset}", archive, download_proxy(state, source))
        data = verified_binary(archive.expanduser(), asset)
        if destination.exists():
            if (
                not destination.is_file()
                or destination.read_bytes() != data
                or not os.access(destination, os.X_OK)
            ):
                raise ValueError(
                    "an unrelated or non-executable binary already occupies the destination"
                )
            return {
                "binary": str(destination),
                "version": VERSION,
                "status": "already_installed",
            }
        binary_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary_binary = tempfile.mkstemp(
            prefix=".cli-proxy-", dir=binary_dir
        )
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
            os.chmod(temporary_binary, 0o700)
            # Atomic creation without overwriting an installation made concurrently.
            os.link(temporary_binary, destination)
        finally:
            os.unlink(temporary_binary)
    return {"binary": str(destination), "version": VERSION, "status": "installed"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    parser.add_argument(
        "--archive", type=Path, help="offline official archive for this platform"
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="private account export supplying the download proxy",
    )
    args = parser.parse_args()
    try:
        result = install(args.state_dir, args.archive, args.source)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        tarfile.TarError,
        subprocess.SubprocessError,
    ):
        parser.exit(
            1,
            "Proxy installation failed: check supported platform, release checksum, private proxy and destination. Existing credentials are unchanged.\n",
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
