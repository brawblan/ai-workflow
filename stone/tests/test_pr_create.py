"""Issue #295: `stone pr-create` and `stone pr-edit` check the PR body before they call gh."""

import contextlib
import io
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stone import cli

REPO = Path(__file__).resolve().parents[2]
STE = Path("plugins/cornerstone/skills/ste-writing/references/ste.md")
GOOD = """## Summary

Add the new command.

## Evidence

The unit tests pass.

## Decision log

None. No choice was needed.

## Review findings

None. No finding was open.

## Confidence

High. The tests cover the change.
"""
BAD_K14 = "## Summary\n\nAdd the new command.\n"
FAKE_GH = """#!/bin/sh
{ echo "CWD=$(pwd -P)"; for a in "$@"; do echo "ARG=$a"; done; echo "--"; } >> "$GH_LOG"
exit "${GH_EXIT:-0}"
"""
# A stub for K7: it prints a line, and it fails if the body has the word FAILK7.
STUB_K7 = """import sys
args = sys.argv[1:]
open("k7_args.txt", "w").write(" ".join(args))
body = open(args[args.index("--body") + 1]).read()
print("K7-STUB-LINE")
sys.exit(1 if "FAILK7" in body else 0)
"""


class PrCreateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        base = Path(self.folder.name).resolve()
        self.root = base / "repo"
        self.bin = base / "bin"
        self.nogh = base / "nogh"
        for path in (self.root / ".cornerstone" / "checks", self.bin, self.nogh):
            path.mkdir(parents=True)
        (self.root / ".cornerstone" / "config.yaml").write_text(
            "branches: {integration: dev, main: main}\n", encoding="utf-8")
        self.script = self.root / ".cornerstone" / "checks" / "change_size.py"
        self.script.write_text(STUB_K7, encoding="utf-8")
        (self.root / STE).parent.mkdir(parents=True)
        shutil.copy(REPO / STE, self.root / STE)
        if (REPO / "docs/style/ste.md").exists():
            (self.root / "docs/style").mkdir(parents=True)
            shutil.copy(REPO / "docs/style/ste.md", self.root / "docs/style/ste.md")
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        self.log = base / "gh.log"
        self.body = base / "body.md"
        self.body.write_text(GOOD, encoding="utf-8")
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "GH_LOG": str(self.log)}

    def run_cmd(self, *argv: str, env: dict[str, str] | None = None) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or self.env), contextlib.redirect_stdout(out):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def create(self, *extra: str, body: Path | None = None) -> tuple[int, str]:
        return self.run_cmd("pr-create", "--root", str(self.root),
                            "--body-file", str(body or self.body), *extra)

    def gh_log(self) -> str:
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""

    def gh_args(self) -> list[str]:
        return [x[4:] for x in self.gh_log().splitlines() if x.startswith("ARG=")]

    def k7_args(self) -> str:
        return (self.root / "k7_args.txt").read_text(encoding="utf-8")

    # AC 1 and 2
    def test_ac1_checks_run_in_order_k17_k14_k7(self) -> None:
        _, out = self.create("--dry-run")
        self.assertLess(out.index("K17"), out.index("K14"))
        self.assertLess(out.index("K14"), out.index("K7"))

    def test_ac2_failing_body_makes_no_gh_call(self) -> None:
        self.body.write_text(BAD_K14, encoding="utf-8")
        self.create("--title", "T")
        self.assertEqual(self.gh_log(), "")

    def test_ac2_failing_body_exits_1(self) -> None:
        self.body.write_text(BAD_K14, encoding="utf-8")
        self.assertEqual(self.create()[0], 1)

    def test_ac2_k14_failure_prints_its_findings(self) -> None:
        self.body.write_text(BAD_K14, encoding="utf-8")
        _, out = self.create()
        self.assertIn("K14 findings:", out)
        self.assertIn("Evidence", out)

    def test_ac2_k17_failure_prints_findings_and_blocks(self) -> None:
        self.body.write_text(GOOD.replace("Add the new command.",
                                          "We simply leverage a robust approach easily."),
                             encoding="utf-8")
        code, out = self.create()
        self.assertEqual((code, "K17 findings:" in out, self.gh_log()), (1, True, ""))

    def test_ac2_k7_failure_blocks_and_prints_findings(self) -> None:
        self.body.write_text(GOOD + "\nFAILK7\n", encoding="utf-8")
        code, out = self.create()
        self.assertEqual((code, "K7 findings:" in out, "K7-STUB-LINE" in out), (1, True, True))

    def test_ac2_all_three_checks_run_when_the_first_fails(self) -> None:
        self.body.write_text("We simply leverage FAILK7\n", encoding="utf-8")
        _, out = self.create()
        for name in ("K17 findings:", "K14 findings:", "K7 findings:"):
            self.assertIn(name, out)

    def test_ac2_passing_check_has_no_findings_section(self) -> None:
        self.body.write_text(BAD_K14, encoding="utf-8")
        _, out = self.create()
        self.assertNotIn("K7 findings:", out)

    # AC 3
    def test_ac3_passing_body_calls_gh_pr_create_with_body_file(self) -> None:
        code, _ = self.create()
        self.assertEqual(code, 0)
        self.assertEqual(self.gh_args()[:4], ["pr", "create", "--body-file", str(self.body)])

    def test_ac3_other_options_pass_unchanged_and_in_order(self) -> None:
        self.create("--title", "My title", "--draft", "--label", "a", "--reviewer=bob")
        self.assertEqual(self.gh_args()[4:],
                         ["--title", "My title", "--draft", "--label", "a", "--reviewer=bob"])

    def test_ac3_returns_the_gh_exit_code(self) -> None:
        env = {**self.env, "GH_EXIT": "7"}
        self.assertEqual(self.run_cmd("pr-create", "--root", str(self.root),
                                      "--body-file", str(self.body), env=env)[0], 7)

    def test_ac3_gh_runs_in_root_with_absolute_body_path(self) -> None:
        body = self.root / "rel.md"
        body.write_text(GOOD, encoding="utf-8")
        with contextlib.chdir(self.root.parent):
            self.run_cmd("pr-create", "--root", "repo", "--body-file", "repo/rel.md")
        self.assertIn(f"CWD={self.root}", self.gh_log())
        self.assertIn(str(body), self.gh_args())

    # AC 4
    def test_ac4_no_base_uses_the_integration_branch_for_k7(self) -> None:
        self.create()
        self.assertTrue(self.k7_args().startswith("origin/dev "))

    def test_ac4_no_base_passes_no_base_to_gh(self) -> None:
        self.create()
        self.assertNotIn("--base", self.gh_args())

    def test_ac4_integration_branch_comes_from_the_config(self) -> None:
        (self.root / ".cornerstone" / "config.yaml").write_text(
            "branches: {integration: trunk, main: main}\n", encoding="utf-8")
        self.create()
        self.assertTrue(self.k7_args().startswith("origin/trunk "))

    def test_ac4_base_dev_gives_origin_dev_to_k7_and_dev_to_gh(self) -> None:
        self.create("--base", "dev")
        self.assertTrue(self.k7_args().startswith("origin/dev "))
        self.assertEqual(self.gh_args()[4:], ["--base", "dev"])

    def test_ac4_base_origin_dev_gives_dev_to_gh(self) -> None:
        self.create("--base", "origin/dev")
        self.assertTrue(self.k7_args().startswith("origin/dev "))
        self.assertEqual(self.gh_args()[4:], ["--base", "dev"])

    def test_ac4_base_other_branch_goes_to_k7(self) -> None:
        self.create("--base", "release")
        self.assertTrue(self.k7_args().startswith("origin/release "))

    # AC 5
    def test_ac5_pr_edit_calls_gh_pr_edit_with_number(self) -> None:
        code, _ = self.run_cmd("pr-edit", "12", "--root", str(self.root),
                               "--body-file", str(self.body))
        self.assertEqual(code, 0)
        self.assertEqual(self.gh_args(), ["pr", "edit", "12", "--body-file", str(self.body)])

    def test_ac5_pr_edit_says_ci_reads_the_body_after_a_new_commit(self) -> None:
        _, out = self.run_cmd("pr-edit", "12", "--root", str(self.root),
                              "--body-file", str(self.body))
        self.assertIn("CI reads the new body only after a new commit", out)
        self.assertIn("close and reopen", out)

    def test_ac5_pr_edit_failing_body_makes_no_gh_call(self) -> None:
        self.body.write_text(BAD_K14, encoding="utf-8")
        code, _ = self.run_cmd("pr-edit", "12", "--root", str(self.root),
                               "--body-file", str(self.body))
        self.assertEqual((code, self.gh_log()), (1, ""))

    def test_ac5_pr_edit_without_a_number_exits_2_and_makes_no_gh_call(self) -> None:
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            self.run_cmd("pr-edit", "--root", str(self.root), "--body-file", str(self.body))
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(self.gh_log(), "")

    def test_ac5_pr_create_output_has_no_ci_note(self) -> None:
        _, out = self.create()
        self.assertNotIn("CI reads the new body", out)

    # AC 6
    def test_ac6_dry_run_makes_no_gh_call(self) -> None:
        code, _ = self.create("--dry-run")
        self.assertEqual((code, self.gh_log()), (0, ""))

    def test_ac6_dry_run_prints_the_gh_command(self) -> None:
        _, out = self.create("--dry-run", "--title", "My title")
        self.assertIn(f"gh pr create --body-file {self.body} --title 'My title'", out)

    def test_ac6_dry_run_runs_the_checks_and_fails_on_a_bad_body(self) -> None:
        self.body.write_text(BAD_K14, encoding="utf-8")
        code, out = self.create("--dry-run")
        self.assertEqual((code, "K14 findings:" in out), (1, True))

    def test_ac6_dry_run_needs_no_gh_on_path(self) -> None:
        env = {"PATH": str(self.nogh), "GH_LOG": str(self.log)}
        code, _ = self.run_cmd("pr-create", "--root", str(self.root),
                               "--body-file", str(self.body), "--dry-run", env=env)
        self.assertEqual(code, 0)

    # AC 8
    def test_ac8_no_gh_exits_2_and_says_so(self) -> None:
        env = {"PATH": str(self.nogh), "GH_LOG": str(self.log)}
        code, out = self.run_cmd("pr-create", "--root", str(self.root),
                                 "--body-file", str(self.body), env=env)
        self.assertEqual((code, "gh is not on PATH" in out), (2, True))

    def test_ac8_pr_edit_no_gh_exits_2(self) -> None:
        env = {"PATH": str(self.nogh), "GH_LOG": str(self.log)}
        code, _ = self.run_cmd("pr-edit", "1", "--root", str(self.root),
                               "--body-file", str(self.body), env=env)
        self.assertEqual(code, 2)

    # Refusals
    def test_refuses_body_changing_gh_options(self) -> None:
        for flag in ("--body", "-b", "--fill", "--web", "--template", "--body=x", "--fill-first"):
            with self.subTest(flag=flag):
                code, out = self.create(flag)
                self.assertEqual((code, self.gh_log()), (2, ""))
                self.assertIn("--body-file", out)

    def test_refuses_stdin_body_file(self) -> None:
        code, _ = self.run_cmd("pr-create", "--root", str(self.root), "--body-file", "-")
        self.assertEqual((code, self.gh_log()), (2, ""))

    def test_unreadable_body_file_exits_2(self) -> None:
        code, out = self.create(body=self.root / "missing.md")
        self.assertEqual((code, "cannot read" in out, self.gh_log()), (2, True, ""))

    def test_missing_config_exits_2(self) -> None:
        (self.root / ".cornerstone" / "config.yaml").unlink()
        code, _ = self.create()
        self.assertEqual((code, self.gh_log()), (2, ""))

    def test_missing_change_size_script_exits_2(self) -> None:
        self.script.unlink()
        code, out = self.create()
        self.assertEqual((code, "change_size.py" in out, self.gh_log()), (2, True, ""))

    def test_body_file_is_required(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            self.run_cmd("pr-create", "--root", str(self.root))
        self.assertNotEqual(caught.exception.code, 0)

    # Real K7 on a tiny git repo
    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t",
                        *args], check=True, capture_output=True)

    def real_k7_repo(self, lines: int) -> None:
        shutil.copy(REPO / ".cornerstone/checks/change_size.py", self.script)
        self.git("init", "-q", "-b", "dev")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.git("update-ref", "refs/remotes/origin/dev", "HEAD")
        (self.root / "big.txt").write_text("x\n" * lines, encoding="utf-8")
        self.git("add", "big.txt")
        self.git("commit", "-q", "-m", "change")

    def test_real_k7_passes_a_small_diff(self) -> None:
        self.real_k7_repo(5)
        code, _ = self.create()
        self.assertEqual(code, 0)
        self.assertIn("create", self.gh_args())

    def test_real_k7_blocks_a_big_diff_with_no_waiver(self) -> None:
        self.real_k7_repo(2000)
        code, out = self.create()
        self.assertEqual((code, "K7 findings:" in out, self.gh_log()), (1, True, ""))

    def test_real_k7_passes_a_big_diff_with_a_waiver(self) -> None:
        self.real_k7_repo(2000)
        self.body.write_text(GOOD + "\n## Waiver (P10)\n\nOne generated file.\n", encoding="utf-8")
        self.assertEqual(self.create()[0], 0)


if __name__ == "__main__":
    unittest.main()
