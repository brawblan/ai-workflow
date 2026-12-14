"""Tests for `stone release tag` and `stone release verify` (D143): the checks, the commands that create the tag,
the workflow runs, and the release assets. A fake runner answers for `git` and `gh`."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from stone import cli, release, release_publish

VERSION, TAG, SHA = "1.12.0", "v1.12.0", "abc123def456"
TAG_RULE = {"target": "tag", "enforcement": "active"}
RULESETS = [TAG_RULE, TAG_RULE, {"target": "branch", "enforcement": "active"}]
PAGES = {"workflowName": "pages", "status": "completed", "conclusion": "success", "databaseId": 1}
ZIPAPP = {"workflowName": "zipapp", "status": "completed", "conclusion": "success", "databaseId": 2}
PAYLOAD = b"zip"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()
Answers = dict[tuple[str, ...], tuple[int, str]]
GOOD: Answers = {
    ("gh", "repo", "view"): (0, "acme/tools\n"), ("gh", "api"): (0, json.dumps(RULESETS)),
    ("git", "ls-remote"): (0, ""), ("git", "fetch"): (0, ""), ("git", "rev-parse"): (0, f"{SHA}\n"),
    ("git", "log"): (0, "Merge pull request #12 from acme/dev\n"), ("git", "show"): (0, 'version = "1.12.0"\n'),
}


class FakeRunner:
    def __init__(self, answers: Answers, on_call: Callable[[list[str]], None] | None = None) -> None:
        self.answers, self.on_call, self.calls = answers, on_call, []

    def __call__(self, command: list[str]) -> tuple[int, str]:
        self.calls.append(command)
        if self.on_call is not None:
            self.on_call(command)
        prefixes = [prefix for prefix in self.answers if tuple(command[:len(prefix)]) == prefix]
        return self.answers[max(prefixes, key=len)] if prefixes else (1, "no fake")


def ran(fake: FakeRunner, prefix: list[str]) -> bool:
    return any(call[:len(prefix)] == prefix for call in fake.calls)


def upgrades_text() -> str:
    """Return upgrades.yaml with 1.12.0 (not released yet) and 1.11.0 (released)."""
    config = "    config: {added: [], renamed: [], removed: []}\n"
    return ("versions:\n  - version: 1.12.0\n    kind: minor\n    released: null\n"
            "    summary: New command stone verify runs the checks.\n" + config +
            "    steps:\n      - \"Run stone render.\"\n"
            "  - version: 1.11.0\n    kind: minor\n    released: 2026-12-11\n"
            "    summary: New optional keys roles and approvals.\n" + config + "    steps: []\n")


class ScratchRepoTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "framework").mkdir()
        (self.root / "framework" / "upgrades.yaml").write_text(upgrades_text(), encoding="utf-8")


class TagTest(ScratchRepoTest):
    def run_tag(self, fake: FakeRunner, run_it: bool = False,
                ask: Callable[[str], str] = lambda _: "n") -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = release_publish.tag(self.root, VERSION, run_it, runner=fake, ask=ask)
        return code, out.getvalue()

    def test_all_good_gives_four_passing_checks_and_the_sha(self) -> None:
        checks, sha = release_publish.tag_checks(FakeRunner(GOOD), "acme/tools", VERSION)
        self.assertEqual(len(checks), 4)
        self.assertTrue(all(check.ok for check in checks))
        self.assertEqual(sha, SHA)

    def test_each_failing_check_is_not_ok_and_has_a_fix(self) -> None:
        cases = [  # (index of the check, answer key, answer)
            (0, ("gh", "api"), (0, json.dumps([TAG_RULE]))),
            (0, ("gh", "api"), (1, "HTTP 403")),
            (1, ("git", "ls-remote"), (0, f"{SHA}\trefs/tags/{TAG}\n")),
            (2, ("git", "log"), (0, "Squashed commit (#12)\n")),
            (3, ("git", "show"), (0, 'version = "1.11.0"\n')),
            (2, ("git", "fetch"), (1, "fatal: unable to access")),
        ]
        for index, key, answer in cases:
            with self.subTest(key=key, code=answer[0]):
                answers = {**GOOD, key: answer}
                checks, sha = release_publish.tag_checks(FakeRunner(answers), "acme/tools", VERSION)
                self.assertFalse(checks[index].ok)
                self.assertNotEqual(checks[index].fix, "")
                self.assertEqual(sha == "", key == ("git", "fetch"))

    def test_print_only_prints_the_commands_and_runs_nothing(self) -> None:
        fake = FakeRunner(GOOD)
        code, out = self.run_tag(fake)
        self.assertEqual(code, 0)
        self.assertIn(f"git tag {TAG} {SHA}", out)
        self.assertIn(f"git push origin {TAG}", out)
        self.assertTrue(any(f"gh release create {TAG}" in line and "--verify-tag" in line for line in out.splitlines()))
        for prefix in (["git", "tag"], ["git", "push"], ["gh", "release"]):
            self.assertFalse(ran(fake, prefix))

    def test_run_with_no_stops_and_runs_no_tag(self) -> None:
        fake = FakeRunner(GOOD)
        code, _ = self.run_tag(fake, run_it=True, ask=lambda _: "n")
        self.assertEqual(code, 1)
        self.assertFalse(ran(fake, ["git", "tag"]))

    def test_run_with_yes_runs_the_three_commands_in_order(self) -> None:
        answers = {**GOOD, ("git", "tag"): (0, ""), ("git", "push"): (0, ""), ("gh", "release", "create"): (0, "")}
        fake = FakeRunner(answers)
        code, _ = self.run_tag(fake, run_it=True, ask=lambda _: "y")
        self.assertEqual(code, 0)
        self.assertIn(["git", "tag", TAG, SHA], fake.calls)
        names = [call[:2] for call in fake.calls if call[0] in ("git", "gh") and call[1] in ("tag", "push", "release")]
        self.assertEqual(names, [["git", "tag"], ["git", "push"], ["gh", "release"]])

    def test_a_failing_check_creates_nothing(self) -> None:
        fake = FakeRunner({**GOOD, ("git", "show"): (0, 'version = "1.11.0"\n')})
        code, out = self.run_tag(fake, run_it=True, ask=lambda _: "y")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        self.assertFalse(ran(fake, ["git", "tag"]))

    def test_a_version_not_in_upgrades_raises(self) -> None:
        with self.assertRaises(release.ReleaseError):
            release_publish.tag(self.root, "1.13.0", False, runner=FakeRunner(GOOD))

    def test_cli_of_an_unknown_version_exits_2(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["release", "tag", "9.9.9", "--root", str(self.root)])
        self.assertEqual(code, 2)


class VerifyTest(ScratchRepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.folders: list[Path] = []
        self.addCleanup(lambda: [shutil.rmtree(folder, ignore_errors=True) for folder in self.folders])

    def run_verify(self, runs: list[dict[str, object]], digest: str = DIGEST, write: bool = True) -> tuple[int, str]:
        def on_call(command: list[str]) -> None:
            if command[:3] != ["gh", "release", "download"]:
                return
            folder = Path(command[command.index("--dir") + 1])
            self.folders.append(folder)
            if write:
                (folder / "stone.pyz").write_bytes(PAYLOAD)
                (folder / "stone.pyz.sha256").write_text(f"{digest}  stone.pyz\n", encoding="utf-8")

        answers: Answers = {("gh", "repo", "view"): (0, "acme/tools\n"), ("gh", "run", "list"): (0, json.dumps(runs)),
                            ("gh", "release", "download"): (0, "")}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = release_publish.verify(self.root, VERSION, runner=FakeRunner(answers, on_call))
        return code, out.getvalue()

    def test_all_good_passes_and_prints_step_8(self) -> None:
        code, out = self.run_verify([PAGES, ZIPAPP])
        self.assertEqual(code, 0)
        self.assertIn("Step 8", out)
        self.assertNotIn("FAIL", out)

    def test_each_failing_case_fails_and_prints_its_fix(self) -> None:
        failed = {"workflowName": "zipapp", "status": "completed", "conclusion": "failure", "databaseId": 7}
        running = {"workflowName": "pages", "status": "in_progress", "conclusion": None, "databaseId": 3}
        cases = [  # (runs, checksum, write the files, text the output must have)
            ([PAGES, failed], DIGEST, True, "gh run rerun 7"),
            ([ZIPAPP], DIGEST, True, "workflow pages ran"),
            ([running, ZIPAPP], DIGEST, True, "still running"),
            ([PAGES, ZIPAPP], "0" * 64, True, "checksum"),
            ([PAGES, ZIPAPP], DIGEST, False, "FAIL release assets"),
        ]
        for runs, digest, write, text in cases:
            with self.subTest(text=text):
                code, out = self.run_verify(runs, digest, write)
                self.assertEqual(code, 1)
                self.assertIn(text, out)


if __name__ == "__main__":
    unittest.main()
