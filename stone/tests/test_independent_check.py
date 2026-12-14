"""Tests for K26, the tester commit and reviewer report check (D149), and `stone check-independent`."""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from stone import independent_check
from stone.cli import main

GIT = ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
REVIEWED = "## Review findings\n\nNo finding. Confidence high.\n"
WAIVER = "## Waiver (K26)\n\nThe tests are a human patch.\n"


class RepoCase(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.git("init", "-q", "-b", "main")
        self.commit({"README.md": "base\n"}, "chore: base")
        self.git("branch", "base")
        self.git("checkout", "-q", "-b", "work")

    def git(self, *args: str) -> None:
        subprocess.run([*GIT, "-C", str(self.root), *args], check=True, capture_output=True)

    def commit(self, files: dict[str, str], message: str) -> None:
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def check(self, body: str = REVIEWED, config: dict | None = None) -> list:
        return independent_check.check(self.root, "base", body, config)


class TesterCommitTest(RepoCase):
    def test_a_doc_only_diff_needs_no_tester_commit(self) -> None:
        self.commit({"docs/guide.md": "x\n", "NOTES.txt": "y\n"}, "docs: add")
        self.assertEqual(self.check(), [])

    def test_a_code_diff_with_no_tester_commit_has_a_finding(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add\n\nRole: implementer\nActor: agent")
        findings = self.check()
        self.assertEqual([f.check for f in findings], ["K26"])
        self.assertIn("Role: tester", findings[0].message)

    def test_a_tester_commit_passes(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add\n\nRole: implementer\nActor: agent")
        self.commit({"tests/test_app.py": "pass\n"}, "test: add\n\nRole: Tester\nActor: agent")
        self.assertEqual(self.check(), [])

    def test_a_tester_commit_under_a_merge_of_the_base_counts_once(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        self.git("checkout", "-q", "base")
        self.commit({"other.md": "z\n"}, "docs: other\n\nRole: tester")  # a base commit is not in the PR
        self.git("checkout", "-q", "work")
        self.git("merge", "-q", "--no-edit", "base")
        self.assertEqual([f.check for f in self.check()], ["K26"])

    def test_trailers_none_or_notes_skip_the_tester_part(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        for value in ("none", "notes"):
            with self.subTest(value=value):
                self.assertEqual(self.check(config={"commits": {"trailers": value}}), [])


class SplitTrailerTest(RepoCase):
    """A blank line between trailers hides Role from git (D156, D158)."""

    SPLIT = "{role}\n\nActor: agent\n\nCo-Authored-By: A <a@b>"

    def test_a_split_tester_role_counts_as_a_tester_commit(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add\n\nRole: implementer\nActor: agent")
        self.commit({"tests/test_app.py": "pass\n"}, "test: add\n\n" + self.SPLIT.format(role="Role: tester"))
        self.assertEqual(self.check(), [])

    def test_a_split_implementer_role_still_has_the_finding(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add\n\n" + self.SPLIT.format(role="Role: implementer"))
        self.assertEqual([f.check for f in self.check()], ["K26"])

    def test_prose_in_the_last_paragraph_stops_the_fallback(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "subject\n\nRole: tester\n\nThis is a normal sentence.")
        self.assertEqual([f.check for f in self.check()], ["K26"])

    def test_a_contiguous_block_still_counts(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "test: add\n\nRole: tester\nActor: agent\nCo-Authored-By: A <a@b>")
        self.assertEqual(self.check(), [])


class SplitRolesTest(unittest.TestCase):
    def test_an_empty_message_has_no_role(self) -> None:
        self.assertEqual(independent_check.split_roles(""), [])

    def test_a_message_with_no_trailers_has_no_role(self) -> None:
        self.assertEqual(independent_check.split_roles("feat: add\n\nA plain body."), [])

    def test_roles_come_back_from_the_end(self) -> None:
        message = "feat: x\n\nRole: first\n\nRole: second\n\nActor: agent"
        self.assertEqual(independent_check.split_roles(message), ["second", "first"])

    def test_the_key_is_case_insensitive(self) -> None:
        self.assertEqual(independent_check.split_roles("s\n\nrole: tester\n\nACTOR: agent"), ["tester"])

    def test_a_role_above_prose_is_ignored(self) -> None:
        self.assertEqual(independent_check.split_roles("s\n\nRole: tester\n\nSome prose."), [])


class ReviewerReportTest(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.commit({"docs/a.md": "x\n"}, "docs: add")

    def test_no_review_section_has_a_finding(self) -> None:
        self.assertIn("Review findings", self.check("## Summary\n\nA change.\n")[0].message)

    def test_an_empty_review_section_has_a_finding(self) -> None:
        self.assertEqual(len(self.check("## Review findings\n\n\n## Risks\n\nNone.\n")), 1)

    def test_a_filled_review_section_passes(self) -> None:
        self.assertEqual(self.check(), [])


class WaiverTest(RepoCase):
    def test_a_waiver_makes_each_finding_a_warning(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        findings = self.check("## Summary\n\nA change.\n\n" + WAIVER)
        self.assertEqual(len(findings), 2)
        self.assertEqual({f.severity for f in findings}, {"warning"})

    def test_a_findings_with_no_waiver_are_errors(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        self.assertEqual({f.severity for f in self.check("")}, {"error"})

    def test_an_empty_waiver_heading_does_not_count(self) -> None:
        self.assertFalse(independent_check.has_waiver("## Waiver (K26)\n\n"))


class CommandTest(RepoCase):
    def run_command(self, body: str, *args: str) -> tuple[int, str]:
        (self.root / "body.md").write_text(body, encoding="utf-8")
        out = io.StringIO()
        old = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old)
        with redirect_stdout(out):
            code = main(["check-independent", "body.md", "--base", "base", *args])
        return code, out.getvalue()

    def test_warn_mode_exits_0_with_findings(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        code, out = self.run_command("")
        self.assertEqual(code, 0)
        self.assertIn("K26: 2 finding(s), mode warn.", out)

    def test_block_mode_exits_1_with_findings(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        self.assertEqual(self.run_command("", "--mode", "block")[0], 1)

    def test_block_mode_exits_0_with_a_waiver(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        code, out = self.run_command(WAIVER, "--mode", "block")
        self.assertEqual(code, 0)
        self.assertIn("notice", out)

    def test_a_missing_body_file_exits_2(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["check-independent", str(self.root / "none.md"), "--base", "base"])
        self.assertEqual(code, 2)

    def test_a_bad_base_exits_2(self) -> None:
        self.assertEqual(self.run_command(REVIEWED, "--base", "nothing")[0], 2)

    def test_the_github_format_prints_a_warning_annotation(self) -> None:
        self.commit({"src/app.py": "x = 1\n"}, "feat: add")
        self.assertIn("::warning ", self.run_command(REVIEWED, "--format", "github")[1])


if __name__ == "__main__":
    unittest.main()
