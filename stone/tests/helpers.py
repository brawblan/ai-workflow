"""A temp git repo with a Cornerstone config, for the tests of the commands."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from stone import cli

CONFIG = ".cornerstone/config.yaml"
BASE = "framework_version: 2.0.0\ncheck: echo the check ran\nbranches: {integration: dev}\n"


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.git("init", "-q", "-b", "dev")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        self.write(CONFIG, BASE)
        self.write("src/a.txt", "a\n")
        self.commit()
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=True).stdout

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
        """Run the CLI. Return the exit code and the output."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main([*args, "--root", str(self.root)])
        return code, out.getvalue()
