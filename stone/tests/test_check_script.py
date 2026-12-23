"""Tests for check.sh, the one script for all checks of this repo, and for the CI job that runs it."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)


class CheckScriptTests(unittest.TestCase):
    """CI and a person run the same check.sh. The tools are stubs, so only the choice of steps is tested."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        _git(self.root, "init", "-q", "-b", "main")
        _git(self.root, "config", "user.name", "T")
        _git(self.root, "config", "user.email", "t@example.com")
        _write(self.root, "check.sh", (REPO_ROOT / "check.sh").read_text())
        _write(self.root, ".gitignore", "build/\n")
        _write(self.root, "docs/old.md", "old\n")
        _write(self.root, "src/old.py", "x = 1\n")
        for tool in ("python", "pip", "stone", "mkdocs"):
            _write(self.root, f"build/check-venv/bin/{tool}", f'#!/bin/sh\necho "ran {tool} $*"\n')
            (self.root / f"build/check-venv/bin/{tool}").chmod(0o755)
        _write(self.root, "stone/tests/format/check_render_format.sh", "")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "feat: base")
        for name in ("dev", "main"):
            _git(self.root, "update-ref", f"refs/remotes/origin/{name}", "HEAD")

    def check(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", "check.sh", *args], cwd=self.root, capture_output=True, text=True)

    def suite_ran(self, *args: str) -> bool:
        done = self.check(*args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return "run_parallel.py" in done.stdout

    def test_only_a_docs_change_skips_the_suite(self) -> None:
        _write(self.root, "docs/new.md", "new\n")
        self.assertFalse(self.suite_ran())
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "docs: new")
        self.assertFalse(self.suite_ran())

    def test_no_change_runs_the_suite(self) -> None:
        self.assertTrue(self.suite_ran())

    def test_code_with_docs_runs_the_suite(self) -> None:
        _write(self.root, "docs/new.md", "new\n")
        for change in ("README.md", "src/new.py", "docs.py"):
            with self.subTest(change=change):
                _write(self.root, change, "x\n")
                self.assertTrue(self.suite_ran())
                (self.root / change).unlink()

    def test_a_deleted_or_moved_code_file_runs_the_suite(self) -> None:
        _git(self.root, "mv", "src/old.py", "docs/old.py")
        self.assertTrue(self.suite_ran())
        _git(self.root, "commit", "-q", "-m", "refactor: move")
        self.assertTrue(self.suite_ran())

    def test_a_change_of_many_files_runs_the_suite(self) -> None:
        for number in range(1500):  # more than one pipe buffer of names, with the code first
            _write(self.root, f"a/{'long-name-' * 8}{number}.py", "x\n")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "feat: many")
        self.assertTrue(self.suite_ran())

    def test_the_oracle_guard_gets_the_base_and_runs_first(self) -> None:
        ran = [line for line in self.check("origin/main").stdout.splitlines() if line.startswith("ran stone")]
        self.assertEqual(ran[0], "ran stone check-oracles --base origin/main")

    def test_a_missing_base_fails(self) -> None:
        done = self.check("origin/nope")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("stone check", done.stdout)

    def test_a_failed_step_fails_the_script(self) -> None:
        _write(self.root, "build/check-venv/bin/mkdocs", "#!/bin/sh\nexit 3\n")
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAIL docs site", done.stderr)
        self.assertNotIn("run_parallel.py", done.stdout)

    def test_only_a_pr_into_main_skips_k9(self) -> None:
        self.assertNotIn("--skip-k9", self.check("origin/dev").stdout)
        self.assertIn("check-rules --base origin/main --skip-k9", self.check("origin/main").stdout)


class StoneWorkflowTests(unittest.TestCase):
    """The one CI job starts only when a PR is ready, or on a push to a ready PR."""

    def test_the_job_runs_only_the_script_on_a_ready_pr(self) -> None:
        flow = yaml.safe_load((REPO_ROOT / ".github/workflows/stone.yml").read_text())
        self.assertEqual(flow[True], {"pull_request": {  # YAML 1.1 reads the key `on` as true
            "types": ["opened", "reopened", "synchronize", "ready_for_review"]}})
        self.assertTrue(flow["concurrency"]["cancel-in-progress"])
        self.assertEqual(list(flow["jobs"]), ["stone"])  # the required check of dev and main
        job = flow["jobs"]["stone"]
        self.assertEqual(job["if"], "github.event.pull_request.draft == false")
        self.assertEqual([step["run"] for step in job["steps"] if "run" in step],
                         ['bash check.sh "origin/${BASE_REF}"'])
