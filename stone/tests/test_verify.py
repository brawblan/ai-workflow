"""Tests for `stone verify`: the one check that runs before a push and in CI."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import BASE, CONFIG, Repo
from stone import verify

STRATEGY = """---
approved: 2026-12-01
---
## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| export.R1 | b | unit |
"""


class VerifyTest(Repo):
    def check_command(self, command: str, extra: str = "") -> None:
        """Set the check command on the base, and start a branch with one code change."""
        self.write(CONFIG, BASE.replace("echo the check ran", command) + extra)
        self.commit()
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        self.write("src/a.txt", "b\n")
        self.commit()

    def count(self, command: str) -> tuple[str, Path]:
        """Return a command that also writes a line to a file each time it runs, and the file."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runs = Path(folder.name) / "runs"
        return f"echo run >> {runs}; {command}", runs

    def test_a_check_that_passes_gives_0_and_runs_once(self) -> None:
        command, runs = self.count("true")
        self.check_command(command)
        code, out = self.stone("verify")
        self.assertEqual(code, 0, out)
        self.assertEqual(runs.read_text(), "run\n")

    def test_the_git_variables_of_a_hook_do_not_reach_the_check(self) -> None:
        self.check_command('test -z "$GIT_DIR$GIT_INDEX_FILE" && test "$(git rev-parse --show-toplevel)" != ' + str(self.root))
        hook = {"GIT_DIR": str(self.root / ".git"), "GIT_INDEX_FILE": str(self.root / ".git" / "index")}
        with mock.patch.dict(os.environ, hook):
            code, out = self.stone("verify")
        self.assertEqual(code, 0, out)

    def test_a_check_that_fails_runs_twice_and_shows_the_last_lines(self) -> None:
        command, runs = self.count("seq 1 100; exit 3")
        self.check_command(command)
        code, out = self.stone("verify")
        self.assertEqual(code, 1, out)
        self.assertEqual(runs.read_text(), "run\nrun\n")
        self.assertIn("\n100\n", out)
        self.assertNotIn("\n50\n", out)

    def test_a_flaky_check_passes_and_says_so(self) -> None:
        command, runs = self.count("")
        self.check_command(f"{command} test $(wc -l < {runs}) -eq 2")
        code, out = self.stone("verify")
        self.assertEqual(code, 0, out)
        self.assertIn("flaky", out)

    def test_in_ci_a_failed_check_does_not_run_again(self) -> None:
        command, runs = self.count("exit 1")
        self.check_command(command)
        self.assertEqual(self.stone("verify", "--ci")[0], 1)
        self.assertEqual(runs.read_text(), "run\n")

    def test_a_docs_change_runs_only_the_docs_check(self) -> None:
        for extra, expected in (("", ""), ("docs_check: echo docs >> {}\n", "docs\n")):
            with self.subTest(extra=extra):
                command, runs = self.count("true")
                self.write(CONFIG, BASE.replace("echo the check ran", command) + extra.format(runs))
                self.commit()
                self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
                self.write("docs/a.md", f"{extra}\n")
                self.commit()
                self.assertEqual(self.stone("verify")[0], 0)
                self.assertEqual(runs.read_text() if runs.exists() else "", expected)

    def test_a_code_change_with_docs_and_no_change_run_the_check(self) -> None:
        command, runs = self.count("true")
        self.check_command(command)
        self.write("docs/a.md", "a\n")
        self.commit()
        self.stone("verify")
        self.stone("verify", "--base", "HEAD")
        self.assertEqual(runs.read_text(), "run\nrun\n")

    def test_the_clean_worktree_has_only_committed_files_and_is_removed(self) -> None:
        self.check_command("test ! -e new.txt")
        self.write("new.txt", "x\n")
        code, out = self.stone("verify")
        self.assertEqual(code, 0, out)
        self.assertIn("not committed", out)
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        self.assertEqual(self.stone("verify", "--in-place")[0], 1)

    def test_in_place_a_new_code_file_is_not_a_docs_change(self) -> None:
        command, runs = self.count("true")
        self.write(CONFIG, BASE.replace("echo the check ran", command))
        self.commit()
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        self.write("docs/a.md", "a\n")
        self.commit()
        self.write("src/new.txt", "x\n")
        self.assertEqual(self.stone("verify", "--in-place")[0], 0)
        self.assertTrue(runs.exists())

    def test_ci_runs_in_the_checkout(self) -> None:
        self.check_command("test -e built.txt")
        self.write("built.txt", "a setup step of the job made this\n")
        self.assertEqual(self.stone("verify", "--ci")[0], 0)

    def test_clean_worktree_false_runs_in_place(self) -> None:
        self.check_command("test -e new.txt", "verify: {clean_worktree: false}\n")
        self.write("new.txt", "x\n")
        self.assertEqual(self.stone("verify")[0], 0)

    def test_a_changed_oracle_stops_the_check(self) -> None:
        command, runs = self.count("true")
        self.write("tests/oracles/a.test.ts", "expect(1)\n")
        self.check_command(command)
        self.write("tests/oracles/a.test.ts", "expect(2)\n")
        self.commit()
        code, out = self.stone("verify")
        self.assertEqual(code, 1, out)
        self.assertIn("tests/oracles/a.test.ts is changed", out)
        self.assertFalse(runs.exists())
        self.commit("test: new rule\n\nOracle-change: tests/oracles/a.test.ts The owner said yes.")
        self.assertEqual(self.stone("verify")[0], 0)

    def test_a_required_behavior_with_no_test_stops_the_check(self) -> None:
        command, runs = self.count("true")
        self.write("docs/testing-strategy.md", STRATEGY)
        self.check_command(command, "paths: {tests: [tests/]}\n")
        code, out = self.stone("verify")
        self.assertEqual(code, 1, out)
        self.assertIn("export.R1", out)
        self.assertFalse(runs.exists())

    def test_a_docs_change_that_deletes_the_strategy_fails(self) -> None:
        self.write("docs/testing-strategy.md", STRATEGY)
        self.write("tests/a.py", "export_r1\n")
        self.check_command("exit 0", "paths: {tests: [tests/]}\n")
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        self.git("rm", "-q", "docs/testing-strategy.md")
        self.commit()
        code, out = self.stone("verify")
        self.assertEqual(code, 1, out)
        self.assertIn("approved strategy", out)

    def test_a_stone_older_than_the_repo_cannot_run(self) -> None:
        self.write(CONFIG, BASE.replace("2.0.0", "99.0.0"))
        code, out = self.stone("verify", "--in-place")
        self.assertEqual(code, 2)
        self.assertIn("pip install", out)

    def test_a_missing_base_cannot_run(self) -> None:
        self.assertEqual(self.stone("verify", "--base", "origin/nope")[0], 2)

    def test_the_time_zone_is_utc_or_the_one_of_the_repo(self) -> None:
        self.check_command('test "$TZ" = UTC')
        self.assertEqual(self.stone("verify")[0], 0)
        self.check_command('test "$TZ" = Asia/Tokyo', "verify: {tz: Asia/Tokyo}\n")
        self.assertEqual(self.stone("verify")[0], 0)


class NodeTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("v24.1.0", "v24.10.0", "v24.9.0", "v22.0.0"):
            (self.root / "versions/node" / name / "bin").mkdir(parents=True)
        self.env = {"PATH": "", "NVM_DIR": str(self.root)}

    def test_the_newest_folder_of_the_version_is_used(self) -> None:
        for version, expected in (("24", "v24.10.0"), ("24.1", "v24.1.0"), ("22.0.0", "v22.0.0")):
            with self.subTest(version=version):
                self.assertIn(f"/{expected}/bin", verify.node_folder(version, self.env) or "")

    def test_only_a_version_that_the_repo_names_must_exist(self) -> None:
        env = {**self.env, "NVM_DIR": "/nope"}
        self.assertEqual(verify.environment({}, env)["PATH"], "")
        with self.assertRaises(verify.VerifyError):
            verify.environment({"verify": {"node": "24"}}, env)


if __name__ == "__main__":
    unittest.main()
