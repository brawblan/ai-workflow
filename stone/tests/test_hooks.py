"""Tests for the pre-push hook (D142). Render writes the hook from framework_version 1.12.0. `stone hook
install` sets core.hooksPath. A push runs the hook, and the hook runs `stone verify`."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import cli, hooks, render

REPO = Path(__file__).resolve().parents[2]
FRAMEWORK = REPO / "framework"
CONFIG = ".cornerstone/config.yaml"
MANIFEST = ".cornerstone/manifest.yaml"
SHA = "1" * 40
ZERO = "0" * 40
BASE = """framework_version: "{version}"
harness: claude-code
model_profile: claude-5
profiles: [single-ticket]
branches: {{integration: dev, main: main}}
commands:
  install: pip install .
  test_unit: python -m unittest
  all_checks: make check-everything
paths:
  tests: [spec-tests/]
  checks: [ci-checks/]
  plans: docs/plans/
owners: {{default: octocat}}
packs: none
"""
STUB = '#!/bin/sh\necho "$@" >> "LOG"\nexit "${STUB_EXIT:-0}"\n'


def git(root: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run git in the folder and return the result."""
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env=env)


def init_repo(root: Path) -> None:
    """Make a git repo on the dev branch."""
    subprocess.run(["git", "init", "-b", "dev"], cwd=root, check=True, capture_output=True)


def write_hook(root: Path, run_bit: bool = True) -> None:
    """Write the hook file the way render does, with or without the run bit."""
    path = root / hooks.PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(hooks.script(), encoding="utf-8")
    path.chmod(0o755 if run_bit else 0o644)


class TempCase(unittest.TestCase):
    def temp_dir(self) -> Path:
        """Return a new temp folder that is removed after the test."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)


class RenderTest(TempCase):
    def setUp(self) -> None:
        self.root = self.temp_dir()
        (self.root / ".cornerstone").mkdir()

    def render_at(self, version: str) -> None:
        """Write a config with the version and render the repo."""
        (self.root / CONFIG).write_text(BASE.format(version=version), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            render.render(self.root, FRAMEWORK)

    def component_ids(self) -> set[str]:
        """Return the ids of the components in the manifest."""
        data = yaml.safe_load((self.root / MANIFEST).read_text(encoding="utf-8"))
        return {entry["id"] for entry in data["components"]}

    def test_1_12_0_writes_the_hook_with_the_run_bit(self) -> None:
        self.render_at("1.12.0")
        path = self.root / hooks.PATH
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn("stone verify", text)
        self.assertTrue(os.access(path, os.X_OK))
        self.assertIn(hooks.ID, self.component_ids())

    def test_1_11_0_writes_no_hook_and_no_component(self) -> None:
        self.render_at("1.11.0")
        self.assertFalse((self.root / hooks.PATH).exists())
        self.assertNotIn(hooks.ID, self.component_ids())


class ScriptTest(TempCase):
    def setUp(self) -> None:
        self.folder = self.temp_dir()
        self.hook = self.folder / "pre-push"
        self.hook.write_text(hooks.script(), encoding="utf-8")
        self.stub_dir = self.folder / "stub"
        self.stub_dir.mkdir()
        self.log = self.folder / "log.txt"
        stub = self.stub_dir / "stone"
        stub.write_text(STUB.replace("LOG", str(self.log)), encoding="utf-8")
        stub.chmod(0o755)

    def run_hook(self, stdin: str, stub_exit: str = "0", path: str | None = None) -> subprocess.CompletedProcess[str]:
        """Run the hook with sh. Use the stub folder on PATH unless a PATH is given."""
        env = {"PATH": path or f"{self.stub_dir}:/usr/bin:/bin", "STUB_EXIT": stub_exit}
        return subprocess.run(["sh", str(self.hook)], input=stdin, capture_output=True, text=True, env=env)

    def test_a_push_runs_stone_verify(self) -> None:
        result = self.run_hook(f"refs/heads/a {SHA} refs/heads/a {ZERO}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text(encoding="utf-8").strip(), "verify")

    def test_a_delete_push_runs_nothing(self) -> None:
        result = self.run_hook(f"refs/heads/a {ZERO} refs/heads/a {SHA}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.log.exists())

    def test_a_failing_verify_stops_the_push(self) -> None:
        result = self.run_hook(f"refs/heads/a {SHA} refs/heads/a {ZERO}\n", stub_exit="1")
        self.assertEqual(result.returncode, 1)

    def test_no_stone_on_path_stops_the_push(self) -> None:
        if shutil.which("stone", path="/usr/bin:/bin"):
            self.skipTest("a stone command is in /usr/bin or /bin")
        result = self.run_hook(f"refs/heads/a {SHA} refs/heads/a {ZERO}\n", path="/usr/bin:/bin")
        self.assertEqual(result.returncode, 1)
        self.assertIn("stone is not on PATH", result.stderr)


class InstallTest(TempCase):
    def setUp(self) -> None:
        self.root = self.temp_dir()
        init_repo(self.root)

    def hooks_path(self) -> str:
        """Return the value of core.hooksPath, or an empty text if it is not set."""
        return git(self.root, "config", "--get", "core.hooksPath").stdout.strip()

    def test_a_missing_hook_file_gives_exit_2(self) -> None:
        code, _ = hooks.install(self.root, False)
        self.assertEqual(code, 2)

    def test_a_hook_file_gives_exit_0_and_sets_the_folder(self) -> None:
        write_hook(self.root)
        code, _ = hooks.install(self.root, False)
        self.assertEqual(code, 0)
        self.assertEqual(self.hooks_path(), hooks.FOLDER)

    def test_a_second_install_gives_exit_0_and_the_same_config(self) -> None:
        write_hook(self.root)
        first, _ = hooks.install(self.root, False)
        second, _ = hooks.install(self.root, False)
        self.assertEqual(first, 0)
        self.assertEqual(second, 0)
        self.assertEqual(self.hooks_path(), hooks.FOLDER)

    def test_another_hooks_path_stops_the_install_unless_forced(self) -> None:
        write_hook(self.root)
        git(self.root, "config", "core.hooksPath", "other")
        code, _ = hooks.install(self.root, False)
        self.assertEqual(code, 1)
        self.assertEqual(self.hooks_path(), "other")
        code, _ = hooks.install(self.root, True)
        self.assertEqual(code, 0)
        self.assertEqual(self.hooks_path(), hooks.FOLDER)

    def test_install_sets_the_run_bit_when_it_is_missing(self) -> None:
        write_hook(self.root, run_bit=False)
        path = self.root / hooks.PATH
        self.assertFalse(os.access(path, os.X_OK))
        code, _ = hooks.install(self.root, False)
        self.assertEqual(code, 0)
        self.assertTrue(os.access(path, os.X_OK))


class CliTest(TempCase):
    def test_install_with_config_and_hook_gives_exit_0(self) -> None:
        root = self.temp_dir()
        init_repo(root)
        (root / ".cornerstone").mkdir()
        (root / CONFIG).write_text('framework_version: "1.12.0"\n', encoding="utf-8")
        write_hook(root)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["hook", "install", "--root", str(root)])
        self.assertEqual(code, 0)
        self.assertIn("stone hook install", out.getvalue())

    def test_a_root_without_config_gives_exit_2(self) -> None:
        root = self.temp_dir()
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["hook", "install", "--root", str(root)])
        self.assertEqual(code, 2)


class PushTest(TempCase):
    def setUp(self) -> None:
        self.root = self.temp_dir()
        init_repo(self.root)
        (self.root / "README.md").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "-c", "user.email=a@b.c", "-c", "user.name=n", "commit", "-m", "init"],
                       cwd=self.root, check=True, capture_output=True)
        self.remote = self.temp_dir() / "remote.git"
        subprocess.run(["git", "init", "--bare", str(self.remote)], check=True, capture_output=True)
        write_hook(self.root)
        code, _ = hooks.install(self.root, False)
        self.assertEqual(code, 0)
        stub_dir = self.temp_dir()
        stub = stub_dir / "stone"
        stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        stub.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{stub_dir}:{os.environ['PATH']}")

    def test_a_push_fails_when_verify_fails(self) -> None:
        result = git(self.root, "push", str(self.remote), "dev", env=self.env)
        self.assertNotEqual(result.returncode, 0)

    def test_a_push_with_no_verify_succeeds(self) -> None:
        result = git(self.root, "push", "--no-verify", str(self.remote), "dev", env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
