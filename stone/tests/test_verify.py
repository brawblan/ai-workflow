"""Tests for `stone verify`: the one check that runs before a push and in CI."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

from helpers import BASE, CONFIG, Repo
from stone import record, verify
from stone.config import is_release, load

STRATEGY = """---
approved: 2026-12-01
---
## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| export.R1 | b | unit |
"""


class VerifyRepo(Repo):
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


class VerifyTest(VerifyRepo):
    def test_a_check_that_passes_gives_0_and_runs_once(self) -> None:
        command, runs = self.count("true")
        self.check_command(command)
        code, out = self.stone("verify")
        self.assertEqual(code, 0, out)
        self.assertEqual(runs.read_text(), "run\n")

    def test_the_git_variables_of_a_hook_do_not_reach_the_check(self) -> None:
        self.check_command('test -z "$GIT_DIR$GIT_INDEX_FILE"')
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
        code, out = self.stone("verify", "--base", "origin/nope")
        self.assertEqual(code, 2, out)
        self.assertIn("origin/nope not found locally", out)
        self.assertIn("git fetch origin nope", out)

    def test_a_missing_default_base_says_how_to_fetch_or_override_it(self) -> None:
        self.git("update-ref", "-d", "refs/remotes/origin/dev")
        code, out = self.stone("verify")
        self.assertEqual(code, 2, out)
        self.assertIn("origin/dev not found locally", out)
        self.assertIn("git fetch origin dev", out)
        self.assertIn("--base origin/main", out)

    def test_the_time_zone_is_utc_or_the_one_of_the_repo(self) -> None:
        self.check_command('test "$TZ" = UTC')
        self.assertEqual(self.stone("verify")[0], 0)
        self.check_command('test "$TZ" = Asia/Tokyo', "verify: {tz: Asia/Tokyo}\n")
        self.assertEqual(self.stone("verify")[0], 0)


class RecordTest(VerifyRepo):
    """A pass in the clean worktree is saved, so that the pre-push hook does not repeat it."""

    def setUp(self) -> None:
        super().setUp()
        self.command, self.runs = self.count("true")
        self.check_command(self.command)

    def verify(self, *args: str) -> str:
        """Run a check that must pass. Return the output."""
        code, out = self.stone("verify", *args)
        self.assertEqual(code, 0, out)
        return out

    def total(self) -> int:
        return len(self.runs.read_text().splitlines())

    def records(self) -> list[Path]:
        return list((self.root / ".git" / record.FOLDER).iterdir())

    def test_a_second_run_on_the_same_commit_uses_the_record(self) -> None:
        self.verify()
        self.assertIn("passed", self.verify())
        self.assertEqual(self.total(), 1)

    def test_a_push_from_a_linked_worktree_uses_the_record_of_the_repo(self) -> None:
        self.verify()
        linked = self.root.parent / f"{self.root.name}-linked"
        self.git("worktree", "add", "-q", "--detach", str(linked), "HEAD")
        self.addCleanup(self.git, "worktree", "remove", "--force", str(linked))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verify.verify(linked), 0)
        self.assertEqual(self.total(), 1)

    def test_a_new_commit_a_moved_base_and_a_new_command_run_the_check(self) -> None:
        self.verify()
        self.write("src/a.txt", "c\n")
        self.commit()
        self.verify()
        self.assertEqual(self.total(), 2)
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD~1")
        self.verify()
        self.assertEqual(self.total(), 3)
        self.write(CONFIG, self.read(CONFIG).replace("; true", "; true;"))
        self.verify()
        self.assertEqual(self.total(), 4)

    def test_a_new_commit_with_the_same_files_runs_the_check(self) -> None:
        self.verify()
        self.commit("a check can read this message")
        self.verify()
        self.assertEqual(self.total(), 2)

    def test_another_stone_version_runs_the_check(self) -> None:
        self.verify()
        with mock.patch.object(record, "__version__", "99.0.0"):
            self.verify()
        self.assertEqual(self.total(), 2)

    def test_an_old_record_does_not_count_and_is_removed(self) -> None:
        self.verify()
        (old,) = self.records()
        past = time.time() - record.MAX_AGE - 1
        os.utime(old, (past, past))
        self.verify("--base", "HEAD")
        self.assertNotIn(old, self.records())
        self.verify()
        self.assertEqual(self.total(), 3)

    def test_a_failed_check_leaves_no_record(self) -> None:
        self.check_command("exit 1")
        self.assertEqual(self.stone("verify")[0], 1)
        self.assertEqual(self.stone("verify")[0], 1)

    def test_a_failed_run_cancels_an_older_pass(self) -> None:
        switch = self.runs.parent / "broken"
        for again in ("--again", "--all"):
            with self.subTest(again=again):
                switch.unlink(missing_ok=True)
                self.check_command(f"test ! -e {switch}", "slow_checks: [{run: 'true', paths: [web/]}]\n")
                self.verify()
                switch.touch()
                self.assertEqual(self.stone("verify", again)[0], 1)
                self.assertEqual(self.stone("verify")[0], 1)

    def test_a_failure_cancels_the_pass_of_a_run_at_the_same_time(self) -> None:
        self.check_command("exit 1")
        with mock.patch.object(verify, "run_commands", side_effect=lambda commands, cwd, *_: record.save(
                record.path_of(cwd, "origin/dev", {}), commands)):  # the other run saves its pass, and this one fails
            self.assertEqual(self.stone("verify")[0], 1)
        self.assertEqual(self.records(), [])

    def test_a_pass_that_cannot_be_removed_stops_the_run(self) -> None:
        with mock.patch.object(record, "forget", side_effect=PermissionError("no access")):
            code, out = self.stone("verify")
        self.assertEqual(code, 2)
        self.assertIn("no access", out)

    def test_changed_settings_run_the_check(self) -> None:
        self.verify()
        self.write(CONFIG, self.read(CONFIG) + "verify: {tz: Asia/Tokyo}\n")
        self.verify()
        self.assertEqual(self.total(), 2)

    def test_a_pass_that_cannot_be_saved_or_read_is_still_a_pass(self) -> None:
        folder = self.root / ".git" / record.FOLDER
        folder.parent.mkdir(parents=True)
        folder.write_text("a file, so git cannot make the folder")
        self.assertIn("not saved", self.verify())
        folder.unlink()
        self.verify()
        (saved,) = self.records()
        saved.write_text("[")
        self.verify()
        self.assertEqual(self.total(), 3)

    def test_again_ci_and_in_place_do_not_read_the_record(self) -> None:
        self.verify()
        for number, flag in enumerate(("--again", "--ci", "--in-place"), 2):
            self.verify(flag)
            self.assertEqual(self.total(), number, flag)

    def test_ci_and_in_place_do_not_write_a_record(self) -> None:
        self.verify("--ci")
        self.verify("--in-place")
        self.verify()
        self.assertEqual(self.total(), 3)

    def test_the_oracle_guard_runs_with_a_record(self) -> None:
        self.verify()
        with mock.patch.object(verify, "fast_checks", return_value=False):
            self.assertEqual(self.stone("verify")[0], 1)


class SlowChecksTest(VerifyRepo):
    def setUp(self) -> None:
        super().setUp()
        self.command, self.runs = self.count("true")
        self.slow = f"slow_checks:\n  - {{run: 'echo web >> {self.runs}', paths: [web/, '**/*.css']}}\n"

    def change(self, path: str) -> None:
        """Start a branch with a change of only this file."""
        self.write(CONFIG, BASE.replace("dev}", "dev, main: main}").replace("echo the check ran", self.command)
                   + self.slow)
        self.commit()
        for branch in ("dev", "main"):
            self.git("update-ref", f"refs/remotes/origin/{branch}", "HEAD")
        self.write(path, "new\n")
        self.commit()

    def test_it_runs_after_the_check_when_one_of_its_paths_changed(self) -> None:
        for path in ("web/a.ts", "a.css", "src/deep/b.css"):
            with self.subTest(path=path):
                self.runs.unlink(missing_ok=True)
                self.change(path)
                self.assertEqual(self.stone("verify")[0], 0)
                self.assertEqual(self.runs.read_text(), "run\nweb\n")

    def test_a_deleted_file_and_a_docs_change_count_too(self) -> None:
        self.write("web/old.ts", "a\n")
        self.change("src/b.txt")
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        self.git("rm", "-q", "web/old.ts")
        self.commit()
        self.assertEqual(self.stone("verify")[0], 0)
        self.assertEqual(self.runs.read_text(), "run\nweb\n")
        self.runs.unlink()
        self.change("docs/a.css")
        self.assertEqual(self.stone("verify")[0], 0)
        self.assertEqual(self.runs.read_text(), "web\n")

    def test_it_is_skipped_by_name_when_no_path_changed(self) -> None:
        self.change("website/a.ts")
        code, out = self.stone("verify")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.runs.read_text(), "run\n")
        self.assertIn(f"skip echo web >> {self.runs}", out)

    def test_a_release_and_all_run_each_one(self) -> None:
        for args in (("--all",), ("--base", "origin/main"), ("--ci", "--base", "origin/main")):
            for path in ("src/b.txt", "docs/a.md"):
                with self.subTest(args=args, path=path):
                    self.runs.unlink(missing_ok=True)
                    self.change(path)
                    self.assertEqual(self.stone("verify", *args)[0], 0)
                    self.assertEqual(self.runs.read_text(), "run\nweb\n")

    def test_a_failure_fails_the_run_and_leaves_no_record(self) -> None:
        self.slow = self.slow.replace("echo web", "exit 1; echo web")
        self.change("web/a.ts")
        self.assertEqual(self.stone("verify")[0], 1)
        self.assertEqual(self.stone("verify")[0], 1)

    def test_a_failed_check_stops_before_the_slow_checks(self) -> None:
        self.command = "exit 1"
        self.change("web/a.ts")
        self.assertEqual(self.stone("verify")[0], 1)
        self.assertFalse(self.runs.exists())

    def test_a_pass_without_the_slow_checks_does_not_count_for_all(self) -> None:
        self.change("src/b.txt")
        self.stone("verify")
        self.stone("verify", "--all")
        self.assertEqual(self.runs.read_text(), "run\nrun\nweb\n")
        self.stone("verify")
        self.assertEqual(self.runs.read_text(), "run\nrun\nweb\n", "a pass of --all counts for the push")

    def test_a_glob_takes_the_files_in_a_folder_and_a_name_with_brackets_counts(self) -> None:
        for pattern, path in (("pkg/*/e2e/", "pkg/x/e2e/t.ts"), ("pkg/*/e2e", "pkg/x/e2e/deep/t.ts"),
                              ("app/[id]/", "app/[id]/page.ts"), ("app/[slug]/page.ts", "app/[slug]/page.ts"),
                              ("app/[a]/**", "app/[a]/b/c.ts"), ("app/**/[...b]/*.ts", "app/x/[...b]/c.ts"), (".", "top.ts")):
            with self.subTest(pattern=pattern):
                self.runs.unlink(missing_ok=True)
                self.slow = f"slow_checks:\n  - {{run: 'echo web >> {self.runs}', paths: ['{pattern}']}}\n"
                self.change(path)
                self.stone("verify")
                self.assertEqual(self.runs.read_text(), "run\nweb\n")

    def test_the_release_branch_has_a_default_name_and_one_branch_is_no_release(self) -> None:
        for branches, expected in (("{integration: dev}", True), ("{integration: dev, main: main}", True),
                                   ("{main: main}", False), ("{integration: main}", False)):
            with self.subTest(branches=branches):
                config = yaml.safe_load(f"branches: {branches}")
                self.assertEqual(is_release(config, "origin/main"), expected)
                self.assertFalse(is_release(config, "origin/dev"))


class SetupNotesTest(VerifyRepo):
    def linked(self, version: str) -> Path:
        """Return a linked worktree on this version. The main checkout stays on 2.0.0."""
        path = self.root.parent / f"{self.root.name}-linked"
        self.git("worktree", "add", "-q", "--detach", str(path), "HEAD")
        self.addCleanup(self.git, "worktree", "remove", "--force", str(path))
        (path / CONFIG).write_text(BASE.replace("2.0.0", version), encoding="utf-8")
        return path

    def notes(self, root: Path) -> str:
        return "\n".join(verify.setup_notes(root, load(root)))

    def test_an_older_main_checkout_gives_a_note(self) -> None:
        found = self.notes(self.linked("2.0.1"))
        self.assertIn(str(self.root), found)
        self.assertIn("2.0.0", found)

    def test_a_main_checkout_with_the_same_version_or_no_good_config_gives_none(self) -> None:
        path = self.linked("2.0.0")
        self.assertEqual(self.notes(path), "")
        (path / CONFIG).write_text(BASE.replace("2.0.0", "2.0.1"), encoding="utf-8")
        for text in ("check: [\n", "- a\n", "check: a\n"):
            with self.subTest(text=text):
                self.write(CONFIG, text)
                self.assertEqual(self.notes(path), "")
        (self.root / CONFIG).unlink()
        self.assertEqual(self.notes(path), "")

    def test_a_hook_that_is_off_gives_a_note_until_it_is_on(self) -> None:
        self.assertEqual(self.notes(self.root), "")
        self.stone("render")
        self.assertIn("stone hook install", self.notes(self.root))
        self.stone("hook", "install")
        self.assertEqual(self.notes(self.root), "")
        self.git("config", "core.hooksPath", "own")
        self.assertIn("stone hook install", self.notes(self.root))
        self.write("own/pre-push", "#!/bin/sh\n")
        (self.root / "own/pre-push").chmod(0o755)
        self.assertEqual(self.notes(self.root), "")

    def test_verify_prints_the_notes_and_ci_does_not(self) -> None:
        self.stone("render")
        self.commit()
        code, out = self.stone("verify")
        self.assertEqual(code, 0, out)
        self.assertIn("pre-push hook is off", out)
        self.assertNotIn("pre-push hook is off", self.stone("verify", "--ci")[1])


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
