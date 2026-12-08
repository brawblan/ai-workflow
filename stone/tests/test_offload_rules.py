"""Tests for the opt-in `offload` key of the coordinator rules file (D139)."""

from __future__ import annotations

import unittest

from stone import coordinator_rules, framework_check
from stone.render import RenderError
from stone.writing_check import check_text, load_rules

from test_coordinator_rules import DOC, FRAMEWORK, STE, CoordinatorRulesCase

OPENCODE = {"offload": {"executor": "OpenCode", "skill": "opencode-offload"}}
OC_YAML = "offload: {executor: OpenCode, skill: opencode-offload}\n"
HEADING = "## Offload small tasks"
OPENCODE_HEADING = "## Offload small tasks to OpenCode"
ROLE_BULLET = "`Role: tester`"
NEVER_HUMAN = "Never write `Role: human`"


def doc(config: dict, checks: set[str] | None = None, trailers: bool = True) -> str:
    checks = {"K6", "K7"} if checks is None else checks
    return coordinator_rules.document(config, checks, ["tests/"], 300, trailers)


class RenderTest(CoordinatorRulesCase):
    def test_absent_key_has_no_offload_section(self) -> None:
        self.assertNotIn(HEADING, self.rendered())

    def test_none_has_no_section_and_equals_the_text_without_the_key(self) -> None:
        without = self.rendered()
        with_none = self.rendered(extra="offload: none\n")
        self.assertNotIn(HEADING, with_none)
        self.assertEqual(with_none, without)

    def test_opencode_writes_the_section_before_pr_size(self) -> None:
        text = self.rendered(extra="offload: {executor: OpenCode, skill: opencode-offload}\nlimits: {pr_changed_lines: 300}\n")
        self.assertIn(OPENCODE_HEADING, text)
        self.assertLess(text.index(OPENCODE_HEADING), text.index("## PR size"))

    def test_opencode_names_the_skill_and_the_no_commit_rule(self) -> None:
        text = self.rendered(extra="offload: {executor: OpenCode, skill: opencode-offload}\n")
        self.assertIn("`opencode-offload`", text)
        self.assertIn("never commits and it never pushes", text)

    def test_opencode_with_trailers_has_the_role_bullet(self) -> None:
        text = self.rendered(extra="offload: {executor: OpenCode, skill: opencode-offload}\n")
        self.assertIn(ROLE_BULLET, text)
        self.assertIn(NEVER_HUMAN, text)

    def test_opencode_with_trailers_none_has_no_role_bullet(self) -> None:
        text = self.rendered(extra="offload: {executor: OpenCode, skill: opencode-offload}\ncommits: {trailers: none}\n")
        section = text.split(OPENCODE_HEADING, 1)[1].split("\n## ", 1)[0]
        self.assertNotIn(NEVER_HUMAN, section)
        self.assertNotIn(ROLE_BULLET, section)

    def test_coordinator_rules_none_writes_no_file(self) -> None:
        self.configure(extra="offload: {executor: OpenCode, skill: opencode-offload}\ncoordinator_rules: none\n")
        with self.assertRaises(RenderError):
            self.render()
        self.assertFalse((self.root / DOC).exists())

    def test_works_with_the_approvals_key(self) -> None:
        text = self.rendered(extra="offload: {executor: OpenCode, skill: opencode-offload}\napprovals:\n  waivers:\n    approver: agent\n")
        self.assertIn(OPENCODE_HEADING, text)
        self.assertIn("## Steps that you may pass", text)

    def test_the_rendered_section_has_no_k17_error(self) -> None:
        text = self.rendered(extra="offload: {executor: OpenCode, skill: opencode-offload}\n")
        errors = [f for f in check_text(DOC, text, load_rules(STE, None)) if f.severity == "error"]
        self.assertEqual(errors, [])


class DocumentTest(unittest.TestCase):
    def test_custom_executor_shows_and_opencode_does_not(self) -> None:
        text = doc({"offload": {"executor": "Helper", "skill": "helper-offload"}})
        self.assertIn("## Offload small tasks to Helper", text)
        self.assertIn("| Offload to Helper |", text)
        self.assertIn("`helper-offload`", text)
        self.assertNotIn("OpenCode", text)

    def test_trailers_true_with_k6_has_the_bullet(self) -> None:
        text = doc(OPENCODE, trailers=True)
        self.assertIn(ROLE_BULLET, text)
        self.assertIn(NEVER_HUMAN, text)

    def test_trailers_false_has_no_bullet(self) -> None:
        text = doc(OPENCODE, trailers=False)
        self.assertIn(OPENCODE_HEADING, text)
        self.assertNotIn(NEVER_HUMAN, text)

    def test_no_k6_has_no_bullet(self) -> None:
        text = doc(OPENCODE, checks={"K7"}, trailers=True)
        self.assertIn(OPENCODE_HEADING, text)
        self.assertNotIn(NEVER_HUMAN, text)

    def test_none_equals_absent(self) -> None:
        self.assertEqual(doc({"offload": "none"}), doc({}))


class ConfigCheckTest(CoordinatorRulesCase):
    def offload_findings(self, extra: str) -> list:
        self.configure(extra=extra)
        findings = framework_check.check_config(self.root, FRAMEWORK)
        return [f for f in findings if "offload" in f.message]

    def test_bogus_value_is_a_finding(self) -> None:
        self.assertTrue(self.offload_findings("offload: bogus\n"))

    def test_a_list_is_a_finding_and_does_not_raise(self) -> None:
        self.assertTrue(self.offload_findings("offload: [a]\n"))

    def test_opencode_with_rules_off_is_a_finding(self) -> None:
        self.assertTrue(self.offload_findings("offload: {executor: OpenCode, skill: opencode-offload}\ncoordinator_rules: none\n"))

    def test_bad_shapes_are_findings_and_do_not_raise(self) -> None:
        bad = ["offload: {executor: OpenCode}\n", "offload: {skill: opencode-offload}\n",
               "offload: {executor: A, skill: b, extra: c}\n", "offload: \"\"\n",
               "offload: {executor: \"\", skill: b}\n", "offload: {executor: A, skill: \"\"}\n",
               "offload: {executor: 1, skill: b}\n", "offload: {executor: A, skill: [b]}\n",
               "offload: 5\n", "offload: opencode\n", "offload: [a]\n"]
        for extra in bad:
            with self.subTest(extra=extra):
                self.assertTrue(self.offload_findings(extra))

    def test_good_values_are_no_finding(self) -> None:
        for extra in ("", "offload: none\n", "offload: {executor: Helper, skill: helper-offload}\n", OC_YAML):
            with self.subTest(extra=extra):
                self.assertEqual(self.offload_findings(extra), [])


if __name__ == "__main__":
    unittest.main()
