"""`stone approval <step>` tests the evidence of a step that an agent may pass (D138)."""
from __future__ import annotations

import contextlib
import io
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stone import cli, render

REPO = Path(__file__).resolve().parents[2]
BASE = """framework_version: "1.10.0"
harness: claude-code
model_profile: claude-5
profiles: [single-ticket]
branches: {integration: dev, main: main}
commands:
  install: pip install .
  test_unit: python -m unittest
  all_checks: make check-everything
paths:
  tests: [spec-tests/]
  checks: [ci-checks/]
  plans: docs/plans/
owners: {default: octocat}
packs: none
"""
G4 = "approvals:\n  g4: {approver: agent}\n"
G1 = "approvals:\n  g1: {approver: agent}\n"
FAKE_GH = """#!/bin/sh
case "$*" in
  *"checks"*) cat "$GH_DIR/checks.json" ;;
  *) cat "$GH_DIR/view.json" ;;
esac
"""


def body(confidence: str = "High. Tests cover it.", findings: str = "None. No finding.", extra: str = "") -> str:
    return f"## Review findings\n\n{findings}\n\n## Confidence\n\n{confidence}\n\n{extra}"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "repo"
        (self.root / ".cornerstone").mkdir(parents=True)

    def configure(self, extra: str = G4) -> None:
        (self.root / ".cornerstone/config.yaml").write_text(BASE + extra, encoding="utf-8")

    def render(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            render.render(self.root, REPO / "framework")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.root, check=True,
                       capture_output=True)

    def run_cmd(self, *argv: str, text: str | None = None, env: dict | None = None) -> tuple[int, str]:
        args = ["approval", *argv, "--root", str(self.root)]
        if text is not None:
            path = self.tmp / "body.md"
            path.write_text(text, encoding="utf-8")
            args += ["--body-file", str(path)]
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out):
            code = cli.main(args)
        return code, out.getvalue()


class ItemTest(Case):
    def line(self, item: str, text: str | None, step: str = "g4") -> str:
        self.configure()
        _, out = self.run_cmd(step, text=text)
        return next(row for row in out.splitlines() if f" {item}:" in row)

    def test_human_step_prints_the_note_and_runs_no_item(self) -> None:
        self.configure("")
        code, out = self.run_cmd("g4", text=body())
        self.assertEqual(code, 1)
        self.assertIn("A person passes it", out)
        self.assertNotIn("confidence_high", out)

    def test_confidence_high_passes_only_for_high(self) -> None:
        self.assertTrue(self.line("confidence_high", body()).startswith("ok"))
        for level in ("Medium. Some risk.", "medium-high. Some risk."):
            self.assertTrue(self.line("confidence_high", body(level)).startswith("FAIL"), level)
        self.assertTrue(self.line("confidence_high", "## Summary\n\nx\n").startswith("FAIL"))

    def test_reviewer_report(self) -> None:
        for text in ("## Confidence\n\nHigh.\n", body(findings=""), body(findings="One finding of severity high: x")):
            self.assertTrue(self.line("reviewer_report", text).startswith("FAIL"), text)
        ok = body(findings="There is no finding of severity high.")
        self.assertTrue(self.line("reviewer_report", ok).startswith("ok"))

    def test_no_waiver(self) -> None:
        self.assertTrue(self.line("no_waiver", body(extra="## Waiver (P10)\n\nToo big.\n")).startswith("FAIL"))
        self.assertTrue(self.line("no_waiver", body()).startswith("ok"))


class RepoItemTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.configure()
        self.render()
        self.git("init", "-q", "-b", "dev")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.git("checkout", "-q", "-b", "work")

    def change(self, name: str, lines: int = 1) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n" * lines, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def row(self, item: str, text: str | None = None) -> str:
        _, out = self.run_cmd("g4", "--base", "dev", text=text or body())
        return next(row for row in out.splitlines() if f" {item}:" in row)

    def test_no_protected_path(self) -> None:
        self.change("src/a.py")
        self.assertTrue(self.row("no_protected_path").startswith("ok"))
        self.change("spec-tests/test_a.py")
        self.assertTrue(self.row("no_protected_path").startswith("FAIL"))

    def test_tester_commit(self) -> None:
        self.configure("approvals:\n  g4: {approver: agent, evidence: [tester_commit]}\n")
        self.change("src/a.py")
        self.assertTrue(self.row("tester_commit").startswith("FAIL"))
        (self.root / "t.txt").write_text("x\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "test: add\n\nRole: tester\nActor: agent")
        self.assertTrue(self.row("tester_commit").startswith("ok"))

    def test_under_size_limit_ignores_a_waiver(self) -> None:
        self.change("src/a.py", 5000)
        waiver = body(extra="## Waiver (P10)\n\nToo big, accepted.\n")
        self.assertTrue(self.row("under_size_limit", waiver).startswith("FAIL"))

    def test_under_size_limit_passes_a_small_diff(self) -> None:
        self.change("src/a.py", 3)
        self.assertTrue(self.row("under_size_limit").startswith("ok"))


class HostItemTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.configure()
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        self.env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "GH_DIR": str(self.tmp)}

    def host(self, buckets: tuple[str, ...], reviews: list[tuple[str, str]], author: str = "me") -> dict[str, str]:
        rows = ",".join('{"bucket":"%s"}' % bucket for bucket in buckets)
        revs = ",".join('{"state":"%s","author":{"login":"%s"}}' % (state, who) for who, state in reviews)
        (self.tmp / "checks.json").write_text(f"[{rows}]", encoding="utf-8")
        (self.tmp / "view.json").write_text('{"author":{"login":"%s"},"reviews":[%s]}' % (author, revs),
                                             encoding="utf-8")
        _, out = self.run_cmd("protected_paths", "--pr", "7", text=body(), env=self.env)
        return {row.split(":")[0][5:]: row[:4] for row in out.splitlines() if row[:2] in ("ok", "FA")}

    def test_checks_pass_and_human_review(self) -> None:
        self.configure("approvals:\n  protected_paths: {approver: agent}\n")
        got = self.host(("pass", "skipping"), [("bob", "APPROVED")])
        self.assertEqual((got["checks_pass"], got["human_review"]), ("ok  ", "ok  "))

    def test_one_failing_bucket_fails_checks(self) -> None:
        self.configure("approvals:\n  protected_paths: {approver: agent}\n")
        got = self.host(("pass", "fail"), [("bob", "APPROVED")])
        self.assertEqual(got["checks_pass"], "FAIL")

    def test_author_and_bot_approvals_do_not_count(self) -> None:
        self.configure("approvals:\n  protected_paths: {approver: agent}\n")
        got = self.host(("pass",), [("me", "APPROVED"), ("ci[bot]", "APPROVED"), ("bob", "COMMENTED")])
        self.assertEqual(got["human_review"], "FAIL")

    def test_without_pr_both_fail_with_the_hint(self) -> None:
        self.configure("approvals:\n  protected_paths: {approver: agent}\n")
        _, out = self.run_cmd("protected_paths", text=body())
        self.assertEqual(out.count("give the PR with --pr"), 2)


REST_GH = """#!/bin/sh
case "$*" in
  "pr "*) echo "GraphQL refused" >&2; exit 1 ;;
  *"/check-runs"*) cat "$GH_DIR/runs.json" ;;
  *"/status"*) cat "$GH_DIR/status.json" ;;
  *"/reviews"*) cat "$GH_DIR/reviews.json" ;;
  *"/pulls/7") echo '{"head":{"sha":"abc"},"user":{"login":"me"}}' ;;
  *) echo "api refused" >&2; exit 1 ;;
esac
"""


class RestFallbackTest(Case):
    def setUp(self) -> None:
        super().setUp()
        self.configure("approvals:\n  protected_paths: {approver: agent}\n")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "GH_DIR": str(self.tmp)}
        self.fake(REST_GH)

    def fake(self, script: str) -> None:
        gh = self.bin / "gh"
        gh.write_text(script, encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)

    def rest(self, runs: list[tuple[str, str | None]], total: int | None = None, statuses: str = "",
             reviews: str = "") -> dict[str, str]:
        rows = ",".join('{"status":"%s","conclusion":%s}' % (st, f'"{c}"' if c else "null") for st, c in runs)
        (self.tmp / "runs.json").write_text('{"total_count":%d,"check_runs":[%s]}' % (
            len(runs) if total is None else total, rows), encoding="utf-8")
        (self.tmp / "status.json").write_text('{"statuses":[%s]}' % statuses, encoding="utf-8")
        (self.tmp / "reviews.json").write_text("[%s]" % reviews, encoding="utf-8")
        _, out = self.run_cmd("protected_paths", "--pr", "7", text=body(), env=self.env)
        return {row.split(":")[0][5:]: row for row in out.splitlines() if row[:2] in ("ok", "FA")}

    def test_rest_passes_and_counts_reviews(self) -> None:
        bob = '{"state":"APPROVED","user":{"login":"bob"}}'
        got = self.rest([("completed", "success"), ("completed", "skipped")], statuses='{"state":"success"}',
                        reviews=bob)
        self.assertTrue(got["checks_pass"].startswith("ok"), got)
        self.assertTrue(got["human_review"].startswith("ok"), got)

    def test_rest_failed_or_pending_check_never_passes(self) -> None:
        for runs in ([("completed", "failure")], [("in_progress", None)], [("completed", "success"), ("queued", None)]):
            self.assertTrue(self.rest(runs)["checks_pass"].startswith("FAIL"), runs)
        self.assertTrue(self.rest([("completed", "success")], statuses='{"state":"pending"}')["checks_pass"]
                        .startswith("FAIL"))

    def test_rest_more_than_one_page_never_passes(self) -> None:
        self.assertTrue(self.rest([("completed", "success")], total=101)["checks_pass"].startswith("FAIL"))

    def test_rest_author_approval_does_not_count(self) -> None:
        mine = '{"state":"APPROVED","user":{"login":"me"}}'
        self.assertTrue(self.rest([("completed", "success")], reviews=mine)["human_review"].startswith("FAIL"))

    def test_gh_failure_is_a_fail_row_not_a_traceback(self) -> None:
        self.fake("#!/bin/sh\necho nope >&2\nexit 1\n")
        _, out = self.run_cmd("protected_paths", "--pr", "7", text=body(), env=self.env)
        self.assertRegex(out, r"FAIL checks_pass: gh failed")
        self.assertRegex(out, r"FAIL human_review: gh failed")


class ExitAndRulesTest(Case):
    def test_exit_0_only_if_all_items_pass(self) -> None:
        self.configure(G1)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\ncat \"$GH_DIR/checks.json\"\n", encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "GH_DIR": str(self.tmp)}
        (self.tmp / "checks.json").write_text('[{"bucket":"pass"}]', encoding="utf-8")
        code, out = self.run_cmd("g1", "--pr", "7", env=env)
        self.assertEqual(code, 0, out)
        self.assertIn("An agent may pass it.", out)
        (self.tmp / "checks.json").write_text('[{"bucket":"fail"}]', encoding="utf-8")
        code, out = self.run_cmd("g1", "--pr", "7", env=env)
        self.assertEqual(code, 1)
        self.assertIn("An agent may not pass it.", out)

    def test_rules_file_names_stone_approval_only_with_an_agent_step(self) -> None:
        self.configure(G4)
        self.render()
        text = (self.root / "docs/coordinator-rules.md").read_text(encoding="utf-8")
        self.assertIn("stone approval", text)
        self.configure("")
        self.render()
        text = (self.root / "docs/coordinator-rules.md").read_text(encoding="utf-8")
        self.assertNotIn("stone approval", text)


if __name__ == "__main__":
    unittest.main()
