"""The oracles of this repo: what correct means for the behaviors in docs/testing-strategy.md.

Each test runs the real commands in a temp repo. The folder uses no helper from outside it, so that a change to a
helper cannot weaken an oracle without the owner's yes. Keep this file: without it, unittest does not find the folder.

The shared helpers are in this file and not in a module of their own: a new folder with the name of a module takes
its place, and the guard sees only a new file.
"""


from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CONFIG = ".cornerstone/config.yaml"
BASE = "framework_version: 2.0.0\ncheck: sh check.sh\nbranches: {integration: dev, main: main}\n"
STONE = [sys.executable, "-m", "stone"]


def environment(**more: str) -> dict[str, str]:
    """The variables of each program: the code of this checkout, and no git settings of this computer."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(PYTHONPATH=str(REPO / "stone" / "src"), PYTHONDONTWRITEBYTECODE="1", TZ="UTC",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    env.update(more)
    return env


def temp_folder(test: unittest.TestCase) -> Path:
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return Path(folder.name).resolve()


def run(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run a program. Return the exit code and all its output."""
    done = subprocess.run(args, cwd=cwd, env=env or environment(), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=120)
    return done.returncode, done.stdout


class Project:
    """A repo on the branch `dev`, with a config and a check that passes. `origin/dev` and `origin/main` are at
    its first commit."""

    def __init__(self, test: unittest.TestCase, config: str = BASE, files: dict[str, str] | None = None) -> None:
        self.test = test
        self.root = temp_folder(test)
        self.git("init", "-q", "-b", "dev")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        for path, text in {CONFIG: config, "check.sh": "exit 0\n", **(files or {})}.items():
            self.write(path, text)
        self.commit("base")
        for branch in ("dev", "main"):
            self.git("update-ref", f"refs/remotes/origin/{branch}", "HEAD")

    def git(self, *args: str) -> str:
        code, out = run(["git", *args], self.root)
        self.test.assertEqual(code, 0, f"git {' '.join(args)}: {out}")
        return out.strip()

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def commit(self, message: str = "change") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def stone(self, *args: str) -> tuple[int, str]:
        return run([*STONE, *args], self.root)
