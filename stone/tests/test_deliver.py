"""D148: `stone deliver prepare` and `stone deliver wrap` do the git steps around a PR."""

import contextlib
import io
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stone import cli, deliver

CONFIG = "framework_version: 1.0.0\nprofiles: [PROFILES]\nbranches: {integration: dev, main: main}\n"
FAKE_GH = """#!/bin/sh
echo "pass  unit  1m"
exit "${GH_EXIT:-0}"
"""


IDENTITY = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def commit(cwd, name, text="x\n"):
    Path(cwd, name).write_text(text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", f"add {name}")


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["deliver", *argv])
    return code, out.getvalue()


class DeliverCase(unittest.TestCase):
    def setUp(self):
        identity = mock.patch.dict(os.environ, IDENTITY)  # the rebase in the code commits too, and CI has no git identity
        identity.start()
        self.addCleanup(identity.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.origin, self.work = base / "origin.git", base / "work"
        git(base, "init", "-q", "--bare", "-b", "dev", str(self.origin))
        git(base, "clone", "-q", str(self.origin), str(self.work))
        git(self.work, "checkout", "-q", "-b", "dev")
        (self.work / ".cornerstone").mkdir()
        (self.work / ".cornerstone" / "config.yaml").write_text(CONFIG.replace("PROFILES", "single-ticket"))
        git(self.work, "add", ".cornerstone")
        commit(self.work, "a.txt")
        git(self.work, "push", "-q", "origin", "dev")
        self.other = base / "other"
        git(base, "clone", "-q", str(self.origin), str(self.other))

    def advance_origin(self, name="b.txt"):
        commit(self.other, name)
        git(self.other, "push", "-q", "origin", "dev")

    def prepare(self, *argv):
        return run("prepare", "--root", str(self.work), *argv)


class PrepareTests(DeliverCase):
    def test_reports_branch_counts_files_and_profile(self):
        git(self.work, "checkout", "-q", "-b", "feature/x")
        commit(self.work, "c.txt")
        self.advance_origin()
        (self.work / "new.txt").write_text("y")
        code, out = self.prepare()
        self.assertEqual(code, 0)
        self.assertIn("Base: dev", out)
        self.assertIn("Branch: feature/x", out)
        self.assertIn("Behind origin/dev: 1. Ahead: 1.", out)
        self.assertIn("?? new.txt", out)
        self.assertIn("Profile: single-ticket", out)
        self.assertNotIn("convention", out)

    def test_flags_a_branch_name_off_the_convention(self):
        git(self.work, "checkout", "-q", "-b", "wip")
        commit(self.work, "c.txt")
        self.assertIn("does not match the convention", self.prepare()[1])

    def test_clean_tree_with_nothing_to_ship_exits_1(self):
        code, out = self.prepare()
        self.assertEqual(code, 1)
        self.assertIn("no commit to ship", out)

    def test_several_profiles_ask_the_person(self):
        config = self.work / ".cornerstone" / "config.yaml"
        config.write_text(CONFIG.replace("PROFILES", "single-ticket, spike"))  # an uncommitted change is fine
        self.assertIn("Ask which profile applies", self.prepare()[1])

    def test_branch_creates_a_valid_name_and_refuses_others(self):
        (self.work / "new.txt").write_text("y")
        code, out = self.prepare("--branch", "chore/tidy")
        self.assertEqual((code, git(self.work, "branch", "--show-current").strip()), (0, "chore/tidy"))
        code, out = self.prepare("--branch", "Bad Name")
        self.assertEqual(code, 2)
        self.assertIn("is not a valid branch name", out)
        code, out = self.prepare("--branch", "chore/tidy")
        self.assertEqual(code, 2)
        self.assertIn("exists", out)

    def test_rebase_moves_the_branch_onto_the_base(self):
        git(self.work, "checkout", "-q", "-b", "fix/y")
        commit(self.work, "c.txt")
        self.advance_origin()
        code, out = self.prepare("--rebase")
        self.assertEqual(code, 0)
        self.assertIn("Rebased on origin/dev.", out)
        self.assertTrue((self.work / "b.txt").exists())

    def test_rebase_conflict_is_aborted_and_named(self):
        git(self.work, "checkout", "-q", "-b", "fix/y")
        commit(self.work, "b.txt", "mine\n")
        self.advance_origin("b.txt")
        code, out = self.prepare("--rebase")
        self.assertEqual(code, 1)
        self.assertIn("conflict in: b.txt", out)
        self.assertEqual(git(self.work, "status", "--porcelain").strip(), "")
        self.assertEqual((self.work / "b.txt").read_text(), "mine\n")

    def test_rebase_refuses_a_pushed_branch_and_a_dirty_tree(self):
        git(self.work, "checkout", "-q", "-b", "fix/y")
        commit(self.work, "c.txt")
        self.advance_origin()
        (self.work / "a.txt").write_text("changed\n")
        self.assertIn("not committed", self.prepare("--rebase")[1])
        git(self.work, "checkout", "-q", "--", "a.txt")
        git(self.work, "push", "-q", "origin", "fix/y")
        code, out = self.prepare("--rebase")
        self.assertEqual(code, 1)
        self.assertIn("Do not rewrite a pushed branch", out)

    def test_no_config_needs_a_base(self):
        (self.work / ".cornerstone" / "config.yaml").unlink()
        (self.work / "new.txt").write_text("y")
        code, out = self.prepare("--base", "dev")
        self.assertEqual(code, 0)
        self.assertIn("needs no Profile line", out)


class WrapTests(DeliverCase):
    def setUp(self):
        super().setUp()
        bin_dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(bin_dir, ignore_errors=True))
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        patcher = mock.patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def wrap(self, *argv):
        return run("wrap", "--root", str(self.work), *argv)

    def test_fast_forwards_local_base_from_another_branch(self):
        git(self.work, "checkout", "-q", "-b", "feature/x")
        self.advance_origin()
        code, out = self.wrap("5")
        self.assertEqual(code, 0)
        self.assertIn("all checks pass", out)
        self.assertEqual(git(self.work, "rev-parse", "dev"), git(self.work, "rev-parse", "origin/dev"))
        self.assertEqual(git(self.work, "branch", "--show-current").strip(), "feature/x")

    def test_fast_forwards_when_on_the_base_branch(self):
        self.advance_origin()
        self.assertEqual(self.wrap()[0], 0)
        self.assertTrue((self.work / "b.txt").exists())

    def test_diverged_base_is_flagged_and_not_reset(self):
        commit(self.work, "mine.txt")
        git(self.work, "checkout", "-q", "-b", "feature/x")
        self.advance_origin()
        code, out = self.wrap()
        self.assertEqual(code, 1)
        self.assertIn("cannot fast-forward", out)
        self.assertNotEqual(git(self.work, "rev-parse", "dev"), git(self.work, "rev-parse", "origin/dev"))

    def test_pending_and_failed_checks_pass_the_exit_code_on(self):
        for exit_code, text in (("8", "pending"), ("1", "failed")):
            with mock.patch.dict(os.environ, {"GH_EXIT": exit_code}):
                code, out = self.wrap()
            self.assertEqual(code, int(exit_code))
            self.assertIn(text, out)

    def test_missing_gh_stops(self):
        with mock.patch("shutil.which", return_value=None):
            code, out = self.wrap()
        self.assertEqual(code, 2)
        self.assertIn("gh is not on PATH", out)


class HelpersTests(unittest.TestCase):
    def test_branch_name_pattern(self):
        for good in ("feature/a", "fix/a-b.c", "chore/x1"):
            self.assertTrue(deliver.BRANCH_NAME.match(good), good)
        for bad in ("main", "feature/", "feature/A", "wip/x", "feature/a b"):
            self.assertFalse(deliver.BRANCH_NAME.match(bad), bad)


if __name__ == "__main__":
    unittest.main()
