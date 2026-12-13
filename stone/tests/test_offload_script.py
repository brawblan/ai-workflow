"""Tests for opencode-offload/scripts/offload.sh in --preflight and --apply modes."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins/cornerstone/skills/opencode-offload/scripts/offload.sh"


GIT = shutil.which("git") or "git"


def run(args: list[str], cwd: Path, path_dirs: list[Path]) -> subprocess.CompletedProcess[str]:
    """Run the script with a small PATH: the given folders, a folder with git, and the system tools.

    The folder with git is new, so the real `opencode` is never on the PATH. On a Mac, `/usr/bin/git`
    is a shim that can fail, so the real `git` is linked in first.
    """
    tools = cwd.parent / "tools"
    tools.mkdir(exist_ok=True)
    if not (tools / "git").exists():
        (tools / "git").symlink_to(GIT)
    env = dict(os.environ, PATH=os.pathsep.join([*map(str, path_dirs), str(tools), "/usr/bin:/bin"]))
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, cwd=cwd, env=env)


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def fake_opencode(folder: Path, signed_in: bool) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    auth = 'echo "Provider  Personal  stored"' if signed_in else ":"
    body = (
        '#!/bin/sh\nif [ "$1" = "--version" ]; then echo "opencode v9.9.9"; fi\n'
        f'if [ "$1" = "auth" ] && [ "$2" = "list" ]; then {auth}; fi\nexit 0\n'
    )
    (folder / "opencode").write_text(body)
    (folder / "opencode").chmod(0o755)


class TestOffloadScript(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def repo(self) -> Path:
        path = self.tmp / "repo"
        path.mkdir()
        git(path, "init", "-q")
        (path / "f.txt").write_text("a\n")
        (path / "AGENTS.md").write_text("x\n")
        git(path, "add", "-A")
        git(path, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "i")
        return path

    def patch_for(self, repo: Path, file: str, new_text: str, name: str) -> Path:
        (repo / file).write_text(new_text)
        patch = self.tmp / f"{name}.patch"
        patch.write_text(git(repo, "diff").stdout)
        git(repo, "checkout", "-q", "--", file)
        return patch

    def assert_fails(self, r: subprocess.CompletedProcess[str], msg: str) -> None:
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn(msg, r.stderr)

    def test_preflight_ready(self) -> None:
        fake_opencode(self.bin, True)
        r = run(["--preflight"], self.repo(), [self.bin])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ready", r.stdout)
        self.assertIn("v9.9.9", r.stdout)

    def test_preflight_not_on_path(self) -> None:
        self.assert_fails(run(["--preflight"], self.repo(), []), "not on PATH")

    def test_preflight_not_signed_in(self) -> None:
        fake_opencode(self.bin, False)
        self.assert_fails(run(["--preflight"], self.repo(), [self.bin]), "not signed in")

    def test_preflight_hides_credentials(self) -> None:
        fake_opencode(self.bin, True)
        r = run(["--preflight"], self.repo(), [self.bin])
        self.assertNotIn("Personal", r.stdout + r.stderr)

    def test_apply_runs_check(self) -> None:
        repo_dir = self.repo()
        patch = self.patch_for(repo_dir, "f.txt", "a\nb\n", "good")
        r = run(["--apply", str(patch), "--check", "grep -q b f.txt"], repo_dir, [])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("b", (repo_dir / "f.txt").read_text())

    def test_apply_check_fails_keeps_patch(self) -> None:
        repo_dir = self.repo()
        patch = self.patch_for(repo_dir, "f.txt", "a\nb\n", "good")
        self.assert_fails(run(["--apply", str(patch), "--check", "false"], repo_dir, []), "checks failed")
        self.assertEqual((repo_dir / "f.txt").read_text(), "a\nb\n")

    def test_apply_rejects_protected_path(self) -> None:
        repo_dir = self.repo()
        patch = self.patch_for(repo_dir, "AGENTS.md", "y\n", "agents")
        self.assert_fails(run(["--apply", str(patch)], repo_dir, []), "protected path")
        self.assertEqual((repo_dir / "AGENTS.md").read_text(), "x\n")

    def test_apply_twice_fails_check(self) -> None:
        repo_dir = self.repo()
        patch = self.patch_for(repo_dir, "f.txt", "a\nb\n", "good")
        first = run(["--apply", str(patch)], repo_dir, [])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assert_fails(run(["--apply", str(patch)], repo_dir, []), "git apply --check failed")

    def test_apply_empty_patch(self) -> None:
        empty = self.tmp / "empty.patch"
        empty.write_text("")
        self.assert_fails(run(["--apply", str(empty)], self.repo(), []), "missing or empty")

    def test_apply_with_task_is_refused(self) -> None:
        repo_dir = self.repo()
        patch = self.patch_for(repo_dir, "f.txt", "a\nb\n", "good")
        self.assert_fails(run(["--apply", str(patch), "--task", "t.md"], repo_dir, []), "separate modes")

    def test_apply_without_check_warns(self) -> None:
        repo_dir = self.repo()
        patch = self.patch_for(repo_dir, "f.txt", "a\nb\n", "good")
        r = run(["--apply", str(patch)], repo_dir, [])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no --check command", r.stdout)
