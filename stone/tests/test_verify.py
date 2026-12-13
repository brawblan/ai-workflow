"""Tests for `stone verify` (D142): the settings, the Node and time zone setup, the steps, the report,
and the CLI in a scratch git repo. The CLI tests need git and sh."""

from __future__ import annotations

import contextlib
import io
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from stone import cli, framework_check, gate, verify

REPO = Path(__file__).resolve().parents[2]
FRAMEWORK = REPO / "framework"


def quote(text: str) -> str:
    """Return the text as a YAML single-quoted value."""
    return "'" + text.replace("'", "''") + "'"


def config_text(command: str, extra: str = "") -> str:
    """Return a small repo config with one command. Add the extra lines at the end."""
    return ("branches: {integration: dev, main: main}\n"
            f"commands: {{all_checks: {quote(command)}}}\n"
            + extra)


class ProblemsTest(unittest.TestCase):
    def test_no_key_has_no_problem(self) -> None:
        self.assertEqual(verify.problems({}), [])

    def test_good_keys_have_no_problem(self) -> None:
        config = {"verify": {"command": "make t", "node": "24.1", "tz": "Asia/Tokyo", "clean_worktree": False}}
        self.assertEqual(verify.problems(config), [])

    def test_value_must_be_a_map(self) -> None:
        self.assertEqual(len(verify.problems({"verify": "make t"})), 1)

    def test_unknown_key_is_a_problem(self) -> None:
        found = verify.problems({"verify": {"color": "red"}})
        self.assertTrue(any("verify.color" in problem for problem in found))

    def test_empty_command_and_tz_are_problems(self) -> None:
        self.assertEqual(len(verify.problems({"verify": {"command": " ", "tz": ""}})), 2)

    def test_node_must_be_a_quoted_version(self) -> None:
        self.assertEqual(len(verify.problems({"verify": {"node": 24}})), 1)
        self.assertEqual(len(verify.problems({"verify": {"node": "node24"}})), 1)

    def test_clean_worktree_must_be_a_bool(self) -> None:
        self.assertEqual(len(verify.problems({"verify": {"clean_worktree": "yes"}})), 1)


class SettingsTest(unittest.TestCase):
    def test_command_comes_from_verify_first(self) -> None:
        config = {"commands": {"all_checks": "make a"}, "verify": {"command": "make b"}}
        self.assertEqual(verify.command_of(config), "make b")

    def test_command_falls_back_to_all_checks(self) -> None:
        self.assertEqual(verify.command_of({"commands": {"all_checks": "make a"}}), "make a")

    def test_no_command_gives_an_empty_text(self) -> None:
        self.assertEqual(verify.command_of({}), "")

    def test_tz_defaults_to_utc(self) -> None:
        self.assertEqual(verify.tz_of({}), "UTC")
        self.assertEqual(verify.tz_of({"verify": {"tz": "Asia/Tokyo"}}), "Asia/Tokyo")

    def test_defaults(self) -> None:
        config = {"commands": {"all_checks": "make a"}}
        self.assertEqual(verify.settings(config), verify.Settings("make a", "24", False, "UTC", True))

    def test_settings_read_the_verify_key(self) -> None:
        config = {"commands": {"all_checks": "make a"},
                  "verify": {"node": "22", "tz": "Asia/Tokyo", "clean_worktree": False}}
        self.assertEqual(verify.settings(config), verify.Settings("make a", "22", True, "Asia/Tokyo", False))

    def test_no_command_raises(self) -> None:
        with self.assertRaises(gate.GateError):
            verify.settings({})

    def test_a_problem_raises(self) -> None:
        config = {"commands": {"all_checks": "make a"}, "verify": {"tz": ""}}
        with self.assertRaises(gate.GateError):
            verify.settings(config)


class StepsTest(unittest.TestCase):
    def test_each_and_part_is_one_step(self) -> None:
        steps = verify.command_steps("echo one && echo two && echo three")
        self.assertEqual([step.command for step in steps], ["echo one", "echo two", "echo three"])

    def test_a_pipe_stays_one_step(self) -> None:
        steps = verify.command_steps("echo one || echo two")
        self.assertEqual([step.command for step in steps], ["echo one || echo two"])

    def test_docs_steps_have_three_named_checks(self) -> None:
        steps = verify.docs_steps("origin/dev")
        self.assertEqual([step.name for step in steps], ["stone check", "K17 writing", "R1 to R4 rules"])
        self.assertIn("--diff origin/dev --mode block", steps[1].command)
        self.assertIn("--base origin/dev", steps[2].command)

    def test_docs_only_needs_files_all_under_docs(self) -> None:
        self.assertTrue(verify.docs_only(["docs/a.md", "docs/b/c.md"]))
        self.assertFalse(verify.docs_only([]))
        self.assertFalse(verify.docs_only(["docs/a.md", "stone/x.py"]))
        self.assertFalse(verify.docs_only(["docsfile.md"]))


class RunStepTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.env = dict(os.environ)
        self.log = io.StringIO()

    def go(self, name: str, command: str) -> verify.Outcome:
        return verify.run_step(verify.Step(name, command), self.folder, self.env, self.log)

    def test_a_passing_step_runs_once(self) -> None:
        outcome = self.go("pass", "true")
        self.assertEqual((outcome.passed, outcome.attempts), (True, 1))

    def test_a_step_that_always_fails_runs_twice(self) -> None:
        outcome = self.go("fail", "false")
        self.assertEqual((outcome.passed, outcome.attempts), (False, 2))
        self.assertIn("(run 2): FAIL", self.log.getvalue())

    def test_a_flaky_step_passes_on_the_second_run(self) -> None:
        marker = shlex.quote(str(self.folder / "flaky.marker"))
        outcome = self.go("flaky", f"test -f {marker} || (touch {marker}; exit 1)")
        self.assertEqual((outcome.passed, outcome.attempts), (True, 2))


class ReportTest(unittest.TestCase):
    def test_a_passing_step_is_one_ok_line(self) -> None:
        text = verify.report(verify.Outcome(verify.Step("lint", "make lint"), True, 0.25, 1, ""))
        self.assertTrue(text.startswith("ok"))
        self.assertEqual(len(text.splitlines()), 1)

    def test_a_flaky_step_says_so(self) -> None:
        text = verify.report(verify.Outcome(verify.Step("lint", "make lint"), True, 0.25, 2, ""))
        self.assertIn("failed once", text)

    def test_a_failed_step_shows_only_the_last_40_lines(self) -> None:
        output = "\n".join(f"line {number}" for number in range(1, 101))
        text = verify.report(verify.Outcome(verify.Step("lint", "make lint"), False, 1.0, 2, output))
        self.assertTrue(text.startswith("FAIL"))
        self.assertIn("line 100", text)
        self.assertNotIn("line 50", text)


class NodeAndEnvironmentTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).resolve()
        self.nvm = base / "nvm"
        for version in ("v24.1.0", "v24.9.2"):
            (self.nvm / "versions" / "node" / version / "bin").mkdir(parents=True)
        self.empty = base / "empty"
        self.empty.mkdir()
        # PATH has no node, so only the fake NVM folder can match.
        self.env = {"PATH": str(self.empty), "NVM_DIR": str(self.nvm)}

    def test_the_highest_matching_version_is_chosen(self) -> None:
        folder, problem = verify.node_bin("24", self.env)
        self.assertEqual((folder, problem), (str(self.nvm / "versions" / "node" / "v24.9.2" / "bin"), ""))

    def test_a_minor_version_matches_only_its_own_folder(self) -> None:
        folder, problem = verify.node_bin("24.1", self.env)
        self.assertEqual((folder, problem), (str(self.nvm / "versions" / "node" / "v24.1.0" / "bin"), ""))

    def test_no_matching_folder_is_a_problem(self) -> None:
        folder, problem = verify.node_bin("99", self.env)
        self.assertEqual(folder, "")
        self.assertNotEqual(problem, "")

    def test_tz_is_set_in_the_env(self) -> None:
        conf = verify.Settings("true", "24", True, "Asia/Tokyo", True)
        env, note = verify.environment(conf, self.env)
        self.assertEqual(env["TZ"], "Asia/Tokyo")
        self.assertEqual(note, "")

    def test_a_missing_node_the_repo_names_is_an_error(self) -> None:
        conf = verify.Settings("true", "99", True, "UTC", True)
        with self.assertRaises(gate.GateError):
            verify.environment(conf, self.env)

    def test_a_missing_default_node_gives_a_note(self) -> None:
        conf = verify.Settings("true", "99", False, "UTC", True)
        env, note = verify.environment(conf, self.env)
        self.assertNotEqual(note, "")
        self.assertEqual(env["TZ"], "UTC")


class CheckConfigTest(unittest.TestCase):
    def test_a_bad_verify_tz_is_a_finding(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / ".cornerstone").mkdir()
        text = "harness: claude-code\nbranches: {integration: dev, main: main}\nverify: {tz: ''}\n"
        (root / ".cornerstone" / "config.yaml").write_text(text, encoding="utf-8")
        messages = [finding.message for finding in framework_check.check_config(root, FRAMEWORK)]
        self.assertTrue(any("verify.tz" in message for message in messages))


class VerifyRepoTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.log = self.base / "verify.log"
        self.count = 0
        self.make_repo()

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.root), "-c", "user.email=a@b.c", "-c", "user.name=n", *args],
                              check=True, capture_output=True, text=True)
        return done.stdout

    def make_repo(self, command: str = "true", extra: str = "", change: str = "code.txt") -> None:
        """Make a scratch repo with a base commit on origin/dev, then one change commit. Set self.root."""
        self.count += 1
        self.root = self.base / f"repo{self.count}"
        self.root.mkdir()
        self.git("init", "-b", "dev")
        (self.root / ".cornerstone").mkdir()
        (self.root / ".cornerstone" / "config.yaml").write_text(config_text(command, extra), encoding="utf-8")
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        path = self.root / change
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("change\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def run_verify(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["verify", "--root", str(self.root), "--log", str(self.log), *args])
        return code, out.getvalue()

    def test_all_checks_pass(self) -> None:
        self.make_repo("echo one && echo two")
        code, out = self.run_verify()
        self.assertEqual(code, 0)
        self.assertIn("stone verify: pass", out)

    def test_a_failing_step_stops_the_run(self) -> None:
        third = self.base / "third.marker"
        self.make_repo(f"echo first && false && touch {third}")
        code, out = self.run_verify()
        self.assertEqual(code, 1)
        self.assertIn("FAIL false", out)
        self.assertFalse(third.exists())
        log = self.log.read_text(encoding="utf-8")
        self.assertIn("== false (run 1): FAIL", log)
        self.assertIn("== false (run 2): FAIL", log)

    def test_a_flaky_step_passes_on_the_second_run(self) -> None:
        marker = shlex.quote(str(self.base / "flaky.marker"))
        self.make_repo(f"test -f {marker} || (touch {marker}; exit 1)")
        code, out = self.run_verify()
        self.assertEqual(code, 0)
        self.assertIn("failed once", out)

    def test_untracked_files_are_not_in_the_clean_worktree(self) -> None:
        self.make_repo("test ! -f untracked.txt")
        (self.root / "untracked.txt").write_text("x\n", encoding="utf-8")
        code, _ = self.run_verify()
        self.assertEqual(code, 0)

    def test_in_place_sees_untracked_files(self) -> None:
        self.make_repo("test -f untracked.txt")
        (self.root / "untracked.txt").write_text("x\n", encoding="utf-8")
        code, _ = self.run_verify("--in-place")
        self.assertEqual(code, 0)

    def test_the_clean_worktree_is_removed_after_the_run(self) -> None:
        self.make_repo("echo one")
        self.run_verify()
        listed = self.git("worktree", "list", "--porcelain")
        self.assertEqual(sum(1 for line in listed.splitlines() if line.startswith("worktree ")), 1)

    def test_tz_is_utc_by_default(self) -> None:
        self.make_repo('test "$TZ" = UTC')
        code, _ = self.run_verify()
        self.assertEqual(code, 0)

    def test_tz_comes_from_the_verify_key(self) -> None:
        self.make_repo('test "$TZ" = Asia/Tokyo', extra="verify: {tz: Asia/Tokyo}\n")
        code, _ = self.run_verify()
        self.assertEqual(code, 0)

    def test_a_docs_only_change_skips_the_unit_suite(self) -> None:
        marker = self.base / "all_checks.marker"
        self.make_repo(f"touch {marker}", change="docs/guide.md")
        _, out = self.run_verify()
        self.assertIn("no unit suite", out.splitlines()[0])
        self.assertFalse(marker.exists())

    def test_a_missing_node_the_repo_names_exits_2(self) -> None:
        self.make_repo("echo one", extra='verify: {node: "99"}\n')
        code, out = self.run_verify()
        self.assertEqual(code, 2)
        self.assertIn("Node 99", out)

    def test_a_missing_config_exits_2(self) -> None:
        self.make_repo()
        (self.root / ".cornerstone" / "config.yaml").unlink()
        code, _ = self.run_verify()
        self.assertEqual(code, 2)

    def test_a_base_that_does_not_exist_exits_2(self) -> None:
        self.make_repo()
        code, out = self.run_verify("--base", "origin/nope")
        self.assertEqual(code, 2)
        self.assertIn("origin/nope", out)


if __name__ == "__main__":
    unittest.main()
