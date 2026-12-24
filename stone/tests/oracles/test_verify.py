"""Oracles for `stone verify`: verify.R1, verify.R2, and verify.R3 of docs/testing-strategy.md."""

from __future__ import annotations

import os
import shlex
import unittest

from . import BASE, STONE, Project, environment, run, temp_folder


class PushTest(unittest.TestCase):
    """The real path: `git push`, the hook that render writes, and `stone verify`."""

    def setUp(self) -> None:
        self.project = Project(self, files={"check.sh": "grep -q good app.txt\n", "app.txt": "good\n"})
        self.assertEqual(self.project.stone("render")[0], 0)
        self.assertEqual(self.project.stone("hook", "install")[0], 0)
        self.project.commit("chore: cornerstone")
        self.remote = temp_folder(self) / "remote.git"
        self.project.git("init", "-q", "--bare", str(self.remote))
        self.project.git("remote", "add", "origin", str(self.remote))
        self.project.git("push", "-q", "--no-verify", "origin", "dev")
        self.project.git("checkout", "-q", "-b", "work")
        tools = temp_folder(self)
        (tools / "stone").write_text(f'#!/bin/sh\nexec {shlex.join(STONE)} "$@"\n')
        (tools / "stone").chmod(0o755)
        self.env = environment(PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")

    def push(self) -> tuple[int, str]:
        return run(["git", "push", "origin", "work"], self.project.root, self.env)

    def remote_work(self) -> str:
        return self.project.git("ls-remote", "origin", "refs/heads/work")

    def test_verify_r1_a_push_with_a_failing_check_is_refused(self) -> None:
        self.project.write("app.txt", "bad\n")
        self.project.commit("feat: break it")
        code, out = self.push()
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.remote_work(), "")
        self.project.write("app.txt", "good again\n")  # not committed
        code, out = self.push()
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.remote_work(), "")
        self.project.commit("fix: it")
        code, out = self.push()
        self.assertEqual(code, 0, out)
        self.assertIn(self.project.git("rev-parse", "HEAD"), self.remote_work())

    def test_verify_r1_a_file_that_is_not_committed_cannot_make_the_check_pass(self) -> None:
        self.project.write("check.sh", "test -f needed.txt\n")
        self.project.commit("feat: the check needs a file")
        self.project.write("needed.txt", "only on this computer\n")
        code, out = self.push()
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.remote_work(), "")


class SavedPassTest(unittest.TestCase):
    def setUp(self) -> None:
        self.broken = temp_folder(self) / "broken"  # something outside the commit that the check reads
        self.project = Project(self, files={"check.sh": f"test ! -e {shlex.quote(str(self.broken))}\n"})

    def assert_verify(self, expected: int, *args: str) -> None:
        code, out = self.project.stone("verify", *args)
        self.assertEqual(code, expected, out)

    def test_verify_r2_a_failure_leaves_no_saved_pass(self) -> None:
        self.assert_verify(0)
        self.broken.touch()
        self.assert_verify(1, "--again")
        self.assert_verify(1)

    def test_verify_r2_a_new_commit_and_a_new_base_run_the_check(self) -> None:
        self.project.commit("one")
        self.assert_verify(0)
        self.broken.touch()
        self.project.commit("two")
        self.assert_verify(1)
        self.broken.unlink()
        self.assert_verify(0)
        self.broken.touch()
        self.project.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        self.assert_verify(1)


class SlowCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.log = temp_folder(self) / "runs"
        slow = (f"slow_checks: [{{run: 'echo web >> {self.log}; sh slow.sh', paths: [web/]}}, "
                f"{{run: 'echo db >> {self.log}', paths: [db/]}}]\n")
        self.project = Project(self, config=BASE + slow, files={"slow.sh": "exit 0\n"})

    def change(self, path: str) -> None:
        self.project.git("checkout", "-q", "-B", "work", "origin/dev")
        self.project.write(path, "new\n")
        self.project.commit(path)

    def runs(self, *args: str) -> int:
        self.log.unlink(missing_ok=True)
        code, out = self.project.stone("verify", "--again", *args)
        self.assertEqual(code, 0, out)
        return len(self.log.read_text().splitlines()) if self.log.exists() else 0

    def test_verify_r3_a_slow_check_runs_when_its_files_change(self) -> None:
        for path, expected in (("web/a.ts", 1), ("web/deep/b.css", 1), ("db/a.sql", 1), ("src/a.py", 0), ("docs/a.md", 0)):
            with self.subTest(path=path):
                self.change(path)
                self.assertEqual(self.runs(), expected)

    def test_verify_r3_a_release_runs_each_slow_check(self) -> None:
        for path in ("src/a.py", "docs/a.md"):
            for args in (("--base", "origin/main"), ("--all",), ("--ci", "--base", "origin/main")):
                with self.subTest(path=path, args=args):
                    self.change(path)
                    self.assertEqual(self.runs(*args), 2)

    def test_verify_r3_a_slow_check_that_fails_fails_the_run(self) -> None:
        self.change("web/a.ts")
        self.project.write("slow.sh", "exit 1\n")
        self.project.commit("break the slow check")
        self.assertEqual(self.project.stone("verify")[0], 1)


if __name__ == "__main__":
    unittest.main()
