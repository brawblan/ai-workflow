"""Tests for the setup leftovers check (D146). Each test builds a small repo in a temp folder."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from stone import cli, leftovers_check, framework_check

FRAMEWORK = Path(__file__).resolve().parents[2] / "framework"
GUIDE = "<!-- Guide: write the vision -->"
CLEAN = "# Agent guide\n\nUse the rules.\n"


class LeftoversCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)

    def tearDown(self) -> None:
        self.folder.cleanup()

    # Helpers

    def write(self, path: str, text: str) -> None:
        full = self.root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text, encoding="utf-8")

    def run_stone_check(self) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["check", "--root", str(self.root), "--framework", str(FRAMEWORK)])
        return code, out.getvalue()

    # check_text

    def test_guide_comment_is_one_warning_with_line_number(self) -> None:
        findings = leftovers_check.check_text(f"Intro\n{GUIDE}\n", "AGENTS.md")
        self.assertEqual(len(findings), 1, findings)
        self.assertEqual(findings[0].line, 2)
        self.assertEqual(findings[0].check, "setup-leftovers")
        self.assertEqual(findings[0].severity, "warning")

    def test_plain_placeholder_is_named_in_the_message(self) -> None:
        findings = leftovers_check.check_text("Run <command> here.\n", "AGENTS.md")
        self.assertEqual(len(findings), 1, findings)
        self.assertIn("<command>", findings[0].message)

    def test_code_span_fence_autolink_tag_and_generic_are_not_placeholders(self) -> None:
        cases = ["Use `<command>` here.\n", "```\n<command>\n```\n", "<https://example.com>\n",
                 "Line <br>\n", "A List<int> value.\n"]
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(leftovers_check.check_text(text, "AGENTS.md"), [])

    def test_todo_is_reported_once_for_its_line(self) -> None:
        findings = leftovers_check.check_text("TODO(owner): ask\n", "AGENTS.md")
        self.assertEqual(len(findings), 1, findings)
        self.assertEqual(findings[0].line, 1)

    def test_todo_in_a_code_span_is_not_reported(self) -> None:
        self.assertEqual(leftovers_check.check_text("Write `TODO(owner): ask`.\n", "AGENTS.md"), [])

    def test_agents_file_of_121_lines_gives_one_finding_at_line_1(self) -> None:
        findings = leftovers_check.check_text("x\n" * 121, "AGENTS.md", is_agents_file=True)
        self.assertEqual(len(findings), 1, findings)
        self.assertEqual(findings[0].line, 1)

    def test_agents_file_of_120_lines_gives_no_finding(self) -> None:
        self.assertEqual(leftovers_check.check_text("x\n" * 120, "AGENTS.md", is_agents_file=True), [])

    def test_long_file_that_is_not_agents_gives_no_finding(self) -> None:
        self.assertEqual(leftovers_check.check_text("x\n" * 121, "docs/x.md"), [])

    # files and run

    def test_files_lists_agents_claude_and_constitution_only(self) -> None:
        for path in ("AGENTS.md", "CLAUDE.md", "constitution/mission.md",
                     "constitution/sub/deep.md", "docs/x.md"):
            self.write(path, CLEAN)
        found = [path.relative_to(self.root).as_posix() for path in leftovers_check.files(self.root)]
        self.assertEqual(found, ["AGENTS.md", "CLAUDE.md", "constitution/mission.md",
                                 "constitution/sub/deep.md"])

    def test_files_is_empty_when_none_of_them_exist(self) -> None:
        self.write("docs/x.md", GUIDE)
        self.assertEqual(leftovers_check.files(self.root), [])

    def test_run_reports_only_the_constitution_file_with_a_guide(self) -> None:
        self.write("AGENTS.md", CLEAN)
        self.write("constitution/mission.md", f"{GUIDE}\n")
        findings = leftovers_check.run(self.root)
        self.assertEqual(len(findings), 1, findings)
        self.assertEqual(findings[0].path, "constitution/mission.md")

    # framework_check and stone check

    def test_framework_check_run_includes_the_leftovers_finding(self) -> None:
        self.write("AGENTS.md", "Use <name> here.\n")
        findings = framework_check.run(self.root, framework=FRAMEWORK)
        self.assertTrue(any(f.check == "setup-leftovers" for f in findings), findings)

    def test_stone_check_exits_0_when_the_only_findings_are_warnings(self) -> None:
        self.write("AGENTS.md", "Use <name> here.\n")
        code, output = self.run_stone_check()
        self.assertEqual(code, 0, output)
        self.assertIn("warning: setup-leftovers:", output)


if __name__ == "__main__":
    unittest.main()
