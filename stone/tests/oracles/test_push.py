"""Oracle for the pre-push hook: verify.R4 of docs/testing-strategy.md."""

from __future__ import annotations

import os
import shlex
import unittest

from . import STONE, Project, environment, run, temp_folder


class OtherCommitTest(unittest.TestCase):
    """`stone verify` checks the commit that is checked out. A push of another one must not use that result."""

    def setUp(self) -> None:
        self.project = Project(self, files={"check.sh": "grep -q good app.txt\n", "app.txt": "good\n"})
        self.assertEqual(self.project.stone("render")[0], 0)
        self.assertEqual(self.project.stone("hook", "install")[0], 0)
        self.project.commit("chore: cornerstone")
        remote = temp_folder(self) / "remote.git"
        self.project.git("init", "-q", "--bare", str(remote))
        self.project.git("remote", "add", "origin", str(remote))
        self.project.git("push", "-q", "--no-verify", "origin", "dev")
        self.project.git("checkout", "-q", "-b", "bad")
        self.project.write("app.txt", "bad\n")
        self.project.commit("feat: break it")
        self.project.git("checkout", "-q", "dev")  # the check of this commit passes
        tools = temp_folder(self)
        (tools / "stone").write_text(f'#!/bin/sh\nexec {shlex.join(STONE)} "$@"\n')
        (tools / "stone").chmod(0o755)
        self.env = environment(PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")

    def push(self, *refs: str) -> tuple[int, str]:
        return run(["git", "push", "origin", *refs], self.project.root, self.env)

    def on_remote(self, ref: str) -> str:
        return self.project.git("ls-remote", "origin", ref)

    def test_verify_r4_a_push_of_a_commit_that_is_not_checked_out_is_refused(self) -> None:
        self.project.git("tag", "light", "bad")
        self.project.git("tag", "-a", "-m", "v1", "annotated", "bad")
        self.project.commit("feat: good work, so that a push of dev has a ref too")
        old_dev = self.on_remote("refs/heads/dev")
        for refs, name in ((["bad"], "refs/heads/bad"), (["bad:other"], "refs/heads/other"),
                           (["dev", "bad"], "refs/heads/bad"), (["light"], "refs/tags/light"),
                           (["annotated"], "refs/tags/annotated"), (["bad~0:refs/heads/by-hash"], "refs/heads/by-hash")):
            with self.subTest(refs=refs):
                code, out = self.push(*refs)
                self.assertNotEqual(code, 0, out)
                self.assertEqual(self.on_remote(name), "")
                self.assertEqual(self.on_remote("refs/heads/dev"), old_dev)

    def test_verify_r4_a_commit_that_only_another_remote_has_is_refused(self) -> None:
        fork = temp_folder(self) / "fork.git"
        self.project.git("init", "-q", "--bare", str(fork))
        self.project.git("remote", "add", "fork", str(fork))
        self.project.git("push", "-q", "--no-verify", "fork", "bad")
        code, out = self.push("bad")
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.on_remote("refs/heads/bad"), "")

    def test_verify_r4_a_commit_that_the_remote_has_can_be_pushed(self) -> None:
        released = self.project.git("rev-parse", "HEAD")
        self.project.write("app.txt", "bad\n")
        self.project.commit("feat: work that fails the check")
        self.project.git("tag", "-a", "-m", "v1", "v1", released)
        for refs, name in ((["v1"], "refs/tags/v1"), ([f"{released}:refs/heads/copy"], "refs/heads/copy")):
            with self.subTest(refs=refs):
                code, out = self.push(*refs)
                self.assertEqual(code, 0, out)
                self.assertNotEqual(self.on_remote(name), "")

    def test_verify_r4_a_delete_needs_no_check(self) -> None:
        self.project.git("push", "-q", "--no-verify", "origin", "bad")
        self.project.write("app.txt", "bad\n")  # the checked-out commit fails too, so a check would stop the delete
        self.project.commit("feat: break dev")
        code, out = self.push("--delete", "bad")
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
