"""Native host checks: no ML libraries or Docker daemon required."""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WindowsHostTests(unittest.TestCase):
    def test_prepare_reads_utf8_under_cp1251_default(self):
        launcher = load("stack_encoding", "local-stack.py")
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary) / "Проект Ильи с пробелами"
            repo.mkdir()
            for directory in (
                "src",
                "migrations",
                "scripts",
                "unified-portal",
                "product_runtime",
            ):
                (repo / directory).mkdir()
            for filename in (
                "src/example.py",
                "migrations/example.py",
                "alembic.ini",
                "requirements.txt",
                "scripts/portal-backend.py",
                "unified-portal/app.js",
            ):
                (repo / filename).write_text("# committed source\n", encoding="utf-8")
            html = "<html><head></head><body>Ипотека: привет 🙂</body></html>"
            for filename in (
                "index.html",
                "site1_cabinet.html",
                "site2_assistant.html",
            ):
                (repo / filename).write_text(html, encoding="utf-8")
            for filename in (
                "backend.Dockerfile",
                "backend_app.py",
                "requirements-backend.lock",
                "web.Dockerfile",
                "nginx.conf",
            ):
                (repo / "product_runtime" / filename).write_text(
                    "fixture\n", encoding="utf-8"
                )
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "-c",
                    "user.name=Windows test",
                    "-c",
                    "user.email=test@example.com",
                    "commit",
                    "-qm",
                    "fixture",
                ],
                check=True,
            )
            revision = subprocess.check_output(
                ["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8"
            ).strip()
            (repo / ".env").write_text(
                "SECRET=local-private-sentinel\n", encoding="utf-8"
            )
            original_read, original_write = Path.read_text, Path.write_text

            def cp_read(path, encoding=None, **kwargs):
                return original_read(path, encoding=encoding or "cp1251", **kwargs)

            def cp_write(path, data, encoding=None, **kwargs):
                return original_write(
                    path, data, encoding=encoding or "cp1251", **kwargs
                )

            with (
                patch.object(launcher, "ROOT", repo),
                patch.object(launcher, "STATE", repo / ".local-stack"),
                patch.object(
                    launcher, "REVISIONS", dict.fromkeys(launcher.REVISIONS, revision)
                ),
                patch.object(launcher, "vendor_icons", lambda web: None),
                patch.object(Path, "read_text", cp_read),
                patch.object(Path, "write_text", cp_write),
            ):
                context = launcher.prepare()
                self.assertIn(
                    "Ипотека: привет 🙂",
                    original_read(context / "web/index.html", encoding="utf-8"),
                )
                self.assertIn(
                    "runtime-config.js",
                    original_read(context / "web/index.html", encoding="utf-8"),
                )
                self.assertFalse(list(context.rglob(".env")))
                env_before = original_read(
                    launcher.STATE / "product.env", encoding="utf-8"
                )
                self.assertEqual(launcher.prepare(), context)
                self.assertEqual(
                    original_read(launcher.STATE / "product.env", encoding="utf-8"),
                    env_before,
                )
                self.assertIn(context.as_posix(), env_before)
                self.assertEqual(
                    json.loads(
                        original_read(
                            context / "SOURCE_REVISIONS.json", encoding="utf-8"
                        )
                    )["frontend"],
                    revision,
                )

    def test_docker_desktop_configuration_is_preserved(self):
        launcher = load("stack_desktop", "local-stack.py")
        original = {
            "DOCKER_CONFIG": r"C:\Users\Илья\.docker",
            "DOCKER_CONTEXT": "desktop-linux",
        }
        with (
            patch.dict(os.environ, original, clear=True),
            patch.object(launcher.sys, "platform", "win32"),
        ):
            env = launcher.docker_environment(None)
            self.assertEqual(env["DOCKER_CONFIG"], original["DOCKER_CONFIG"])
            self.assertEqual(env["DOCKER_CONTEXT"], "desktop-linux")
            self.assertNotIn("DOCKER_HOST", env)
            self.assertEqual(env["PYTHONUTF8"], "1")
            self.assertEqual(
                launcher.docker_environment("test-linux")["DOCKER_CONTEXT"],
                "test-linux",
            )

    def test_compose_plugin_wins_over_installed_legacy_executable(self):
        launcher = load("stack_compose_preference", "local-stack.py")

        def result(command, **kwargs):
            self.assertEqual(command, ["docker", "compose", "version", "--short"])
            return subprocess.CompletedProcess(command, 0, "v2.40.0\n", "")

        with (
            patch.object(launcher.shutil, "which", return_value="installed"),
            patch.object(launcher.subprocess, "run", result),
        ):
            self.assertEqual(launcher.compose_command({}), ["docker", "compose"])

    def test_legacy_compose_only_is_rejected(self):
        launcher = load("stack_compose_legacy", "local-stack.py")

        def result(command, **kwargs):
            return subprocess.CompletedProcess(
                command, 1 if command[0] == "docker" else 0, "1.29.2\n", ""
            )

        with (
            patch.object(launcher.shutil, "which", return_value="installed"),
            patch.object(launcher.subprocess, "run", result),
            self.assertRaisesRegex(RuntimeError, "Compose v2"),
        ):
            launcher.compose_command({})

    def test_preflight_rejects_windows_container_engine(self):
        launcher = load("win_preflight", "windows-stack.py")

        def result(command, env):
            return subprocess.CompletedProcess(
                command, 0, "windows" if command[0] == "docker" else str(ROOT), ""
            )

        with (
            patch.object(launcher.shutil, "which", return_value="installed"),
            patch.object(launcher, "capture", result),
            self.assertRaisesRegex(RuntimeError, "Linux containers"),
        ):
            launcher.preflight({})

    def test_preflight_accepts_compose2_or_newer(self):
        launcher = load("win_compose", "windows-stack.py")

        def result(command, env):
            stdout = (
                "linux"
                if "info" in command
                else "5.5.1"
                if "compose" in command
                else str(ROOT)
            )
            return subprocess.CompletedProcess(command, 0, stdout, "")

        with (
            patch.object(launcher.shutil, "which", return_value="installed"),
            patch.object(launcher, "capture", result),
        ):
            launcher.preflight({})


if __name__ == "__main__":
    unittest.main()
