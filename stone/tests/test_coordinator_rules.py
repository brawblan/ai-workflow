"""Tests for the coordinator rules file: `stone render` writes docs/coordinator-rules.md from
framework_version 1.10.0 (D136). Each test renders into a temp repo with the real framework folder."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import coordinator_rules, framework_check, render
from stone.writing_check import check_text, load_rules

REPO = Path(__file__).resolve().parents[2]
FRAMEWORK = REPO / "framework"
STE = REPO / "plugins" / "cornerstone" / "skills" / "ste-writing" / "references" / "ste.md"
CONFIG = ".cornerstone/config.yaml"
DOC = "docs/coordinator-rules.md"
COMPONENT = "doc.coordinator-rules"
BASE = """framework_version: "{version}"
harness: {harness}
model_profile: {model}
profiles: [single-ticket]
branches: {{integration: dev, main: main}}
commands:
  install: pip install .
  test_unit: python -m unittest
  all_checks: make check-everything
{commands}paths:
  tests: [spec-tests/]
  checks: [ci-checks/]
  plans: docs/plans/
owners: {{default: octocat}}
packs: none
"""


class CoordinatorRulesCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".cornerstone").mkdir()

    def configure(self, version: str = "1.10.0", extra: str = "", commands: str = "",
                  harness: str = "claude-code", model: str = "claude-5") -> None:
        text = BASE.format(version=version, harness=harness, model=model, commands=commands)
        (self.root / CONFIG).write_text(text + extra, encoding="utf-8")

    def render(self) -> render.Result:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            return render.render(self.root, FRAMEWORK)

    def text(self) -> str:
        return (self.root / DOC).read_text(encoding="utf-8")

    def components(self) -> dict:
        data = yaml.safe_load((self.root / ".cornerstone/manifest.yaml").read_text(encoding="utf-8"))
        return {entry["id"]: entry for entry in data["components"]}

    def rendered(self, **kwargs: str) -> str:
        self.configure(**kwargs)
        self.render()
        return self.text()


class SwitchTest(CoordinatorRulesCase):
    def test_default_at_1_10_0_writes_the_file_and_the_component(self) -> None:
        self.configure()
        self.render()
        self.assertTrue((self.root / DOC).is_file())
        entry = self.components()[COMPONENT]
        self.assertEqual(entry["kind"], "doc")
        self.assertEqual(entry["files"], [DOC])

    def test_1_9_0_writes_no_file_and_no_component(self) -> None:
        self.configure("1.9.0")
        self.render()
        self.assertFalse((self.root / DOC).exists())
        self.assertNotIn(COMPONENT, self.components())

    def test_none_writes_no_file_and_no_component(self) -> None:
        self.configure(extra="coordinator_rules: none\n")
        self.render()
        self.assertFalse((self.root / DOC).exists())
        self.assertNotIn(COMPONENT, self.components())

    def test_default_value_writes_the_file(self) -> None:
        self.configure(extra="coordinator_rules: default\n")
        self.render()
        self.assertTrue((self.root / DOC).is_file())

    def test_a_bad_value_is_a_finding_of_the_config_check(self) -> None:
        self.configure(extra="coordinator_rules: bogus\n")
        findings = framework_check.check_config(self.root, FRAMEWORK)
        self.assertTrue(any("coordinator_rules" in finding.message for finding in findings))

    def test_a_good_value_is_no_finding(self) -> None:
        for extra in ("", "coordinator_rules: none\n", "coordinator_rules: default\n"):
            self.configure(extra=extra)
            findings = framework_check.check_config(self.root, FRAMEWORK)
            self.assertFalse(any("coordinator_rules" in finding.message for finding in findings), extra)


class OpenPrTest(CoordinatorRulesCase):
    def test_open_pr_command_is_named_and_gh_by_hand_is_refused(self) -> None:
        text = self.rendered(commands="  open_pr: scripts/open-pr.sh\n")
        self.assertIn("`scripts/open-pr.sh`", text)
        self.assertIn("Do not call `gh pr create` by hand", text)
        self.assertNotIn("gh pr create --base", text)

    def test_without_open_pr_the_text_has_the_gh_command(self) -> None:
        text = self.rendered()
        self.assertIn("gh pr create --base dev --body-file", text)
        self.assertNotIn("by hand", text)


class RepoFactsTest(CoordinatorRulesCase):
    def test_all_checks_command_appears(self) -> None:
        self.assertIn("`make check-everything`", self.rendered())

    def test_k7_limit_appears(self) -> None:
        text = self.rendered(extra="limits: {pr_changed_lines: 300}\n")
        self.assertIn("under 300 changed lines", text)

    def test_protected_paths_hold_the_tests_and_checks_paths(self) -> None:
        text = self.rendered()
        section = text.split("## Protected paths", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`spec-tests/`", section)
        self.assertIn("`ci-checks/`", section)

    def test_integration_branch_is_in_the_change_size_command(self) -> None:
        self.assertIn("change_size.py origin/dev", self.rendered())
        text = self.rendered(extra="")
        self.assertIn("--base dev", text)

    def test_another_integration_branch_is_used(self) -> None:
        self.configure()
        path = self.root / CONFIG
        path.write_text(path.read_text(encoding="utf-8").replace("integration: dev", "integration: develop"),
                        encoding="utf-8")
        self.render()
        self.assertIn("change_size.py origin/develop", self.text())


class RulesTest(CoordinatorRulesCase):
    def test_approval_rules(self) -> None:
        text = self.rendered()
        for phrase in ("Your confidence is medium or low", "The change is risky",
                       "The change touches a protected path", "The PR has a size waiver"):
            self.assertIn(phrase, text)

    def test_go_is_a_start_not_an_approval(self) -> None:
        text = self.rendered()
        self.assertIn('"Go"', text)
        self.assertIn("starts the work", text)
        self.assertIn("does not approve a PR body", text)

    def test_no_verify_rule(self) -> None:
        text = self.rendered()
        self.assertIn("`--no-verify`", text)
        self.assertIn("Do not use `--no-verify` unless the person says so", text)

    def test_a_relay_is_not_the_persons_words(self) -> None:
        self.assertIn("is not the person's words", self.rendered())

    def test_flaky_check_is_run_again(self) -> None:
        text = self.rendered()
        self.assertIn("stone verify", text)
        self.assertIn("make check-everything", text)
        self.assertIn("It runs a failed step again once", text)

    def test_without_a_command_the_text_says_run_the_check_again(self) -> None:
        text = coordinator_rules.document({}, set(), [], None, False)
        self.assertIn("run the check again", text)
        self.assertNotIn("stone verify", text)

    def test_verify_tz_is_in_the_rules_text(self) -> None:
        self.assertIn("Asia/Tokyo", self.rendered(extra="verify: {tz: Asia/Tokyo}\n"))

    def test_session_rules(self) -> None:
        text = self.rendered()
        self.assertIn("Tell the person when the context of your session is large", text)
        self.assertIn("Do not start work that another thread owns", text)

    def test_single_ticket_has_the_k25_transition_table(self) -> None:
        text = self.rendered()
        self.assertIn("(K25)", text)
        self.assertIn("transition table", text)


class TrailersTest(CoordinatorRulesCase):
    def test_trailers_on_name_role_human(self) -> None:
        self.assertIn("Role: human", self.rendered())

    def test_trailers_none_has_no_role_human_but_keeps_the_section(self) -> None:
        text = self.rendered(extra="commits: {trailers: none}\n")
        self.assertNotIn("Role: human", text)
        self.assertIn("## Protected paths", text)
        self.assertIn("`spec-tests/`", text)


class AdoptionTest(CoordinatorRulesCase):
    def test_opt_in_says_the_workflow_runs_on_an_edit(self) -> None:
        text = self.rendered(extra="adoption: opt-in\n")
        self.assertIn("or is edited", text)
        self.assertNotIn("does not start it again", text)

    def test_default_adoption_says_the_workflow_runs_on_an_edit(self) -> None:
        text = self.rendered()
        self.assertIn("or is edited", text)
        self.assertNotIn("does not start it again", text)


class StabilityTest(CoordinatorRulesCase):
    def test_a_second_render_is_idempotent(self) -> None:
        self.configure()
        self.render()
        before = self.text()
        manifest = (self.root / ".cornerstone/manifest.yaml").read_text(encoding="utf-8")
        result = self.render()
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.drift, [])
        self.assertEqual(self.text(), before)
        self.assertEqual((self.root / ".cornerstone/manifest.yaml").read_text(encoding="utf-8"), manifest)

    def test_a_hand_edit_is_drift_at_the_next_render(self) -> None:
        self.configure()
        self.render()
        (self.root / DOC).write_text(self.text() + "\nMy own rule.\n", encoding="utf-8")
        result = self.render()
        self.assertEqual(result.exit_code, 2)
        self.assertIn(DOC, result.drift)
        self.assertIn("My own rule.", self.text())


class WritingTest(CoordinatorRulesCase):
    def errors(self, text: str) -> list:
        rules = load_rules(STE, None)
        return [f for f in check_text(DOC, text, rules) if f.severity == "error"]

    def test_the_text_has_no_k17_error(self) -> None:
        self.assertEqual(self.errors(self.rendered()), [])

    def test_the_text_with_open_pr_and_opt_in_has_no_k17_error(self) -> None:
        text = self.rendered(commands="  open_pr: scripts/open-pr.sh\n", extra="adoption: opt-in\n")
        self.assertEqual(self.errors(text), [])


class OpencodeTest(CoordinatorRulesCase):
    def test_the_same_file_is_rendered_with_opencode(self) -> None:
        claude = self.rendered()
        self.tearDown_root()
        self.configure(harness="opencode", model="opencode-default")
        self.render()
        text = self.text()
        # Only the protected paths of the harness differ. Cut that section and compare the rest.
        def without_protected(value: str) -> str:
            head, rest = value.split("## Protected paths", 1)
            return head + rest.split("\n## ", 1)[1] if "\n## " in rest else head
        self.assertEqual(without_protected(text), without_protected(claude))
        self.assertIn("`spec-tests/`", text)
        self.assertIn("`.opencode/`", text)
        self.assertNotIn("`.claude/`", text)
        self.assertEqual(self.components()[COMPONENT]["files"], [DOC])

    def tearDown_root(self) -> None:
        for path in sorted(self.root.rglob("*"), reverse=True):
            if path.is_file() or path.is_symlink():
                path.unlink()
            elif path != self.root / ".cornerstone":
                path.rmdir()
        (self.root / ".cornerstone").mkdir(exist_ok=True)


if __name__ == "__main__":
    unittest.main()
