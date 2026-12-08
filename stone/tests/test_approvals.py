"""Tests for the `roles` and `approvals` keys of the repo config (D138, customization.md)."""

from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

from stone import approvals, coordinator_rules, framework_check
from test_coordinator_rules import FRAMEWORK, CoordinatorRulesCase

ROLE_NAMES = ["shaper", "planner", "implementer", "tester", "reviewer", "investigator", "generator",
              "maintainer", "human"]
STEPS = ["g1", "g2", "g4", "protected_paths", "waivers"]
PERSON = "A change to a protected path."
WAIVER = "A size waiver."


def block(text: str) -> str:
    """Return the rules text between '## Steps that you may pass' and the next heading."""
    start = text.index("## Steps that you may pass")
    rest = text[start + 5:]
    end = rest.find("\n## ")
    return rest if end < 0 else rest[:end]


CHECKS = {"K6", "K7", "K14", "K25"}
PATHS = [".cornerstone/", ".claude/", "stone/tests/"]
OWN_WORDS = ["A push.", "Auto-merge.", "A change to a protected path.", "A size waiver.", "The option `--no-verify`."]


def doc(config: dict, trailers: bool = True) -> str:
    return coordinator_rules.document(config, CHECKS, PATHS, 400, trailers)


def old_module():
    """Load coordinator_rules.py of origin/dev as a separate module, or skip."""
    git = subprocess.run(["git", "show", "origin/dev:stone/src/stone/coordinator_rules.py"],
                         capture_output=True, text=True, cwd=Path(__file__).parent)
    if git.returncode != 0:
        raise unittest.SkipTest("origin/dev is not available")
    tmp = tempfile.TemporaryDirectory()
    path = Path(tmp.name) / "old_coordinator_rules.py"
    path.write_text(git.stdout, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("old_coordinator_rules", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tmp.cleanup()
    return module


class ReviewFixesTest(unittest.TestCase):
    def test_default_own_words_list_order(self) -> None:
        text = doc({})
        part = text[text.index("These actions need the person's own words"):text.index("A relay from")]
        items = [line[2:] for line in part.splitlines() if line.startswith("- ")]
        self.assertEqual(items, OWN_WORDS)

    def test_default_document_equals_origin_dev(self) -> None:
        old = old_module()
        for config in ({}, {"adoption": "opt-in"}):
            for trailers in (True, False):
                with self.subTest(config=config, trailers=trailers):
                    self.assertEqual(doc(config, trailers),
                                     old.document(config, CHECKS, PATHS, 400, trailers))

    def test_pr_size_with_agent_waivers_points_to_evidence(self) -> None:
        text = doc({"approvals": {"waivers": {"approver": "agent"}}})
        size = text[text.index("## PR size"):]
        size = size[:size.find("\n## ", 5)] if "\n## " in size[5:] else size
        self.assertNotIn("own words", size)
        self.assertIn("evidence of the waivers step", size)

    def test_pr_size_with_human_waivers_keeps_old_text(self) -> None:
        for config in ({}, {"approvals": {"waivers": {"approver": "human"}}}):
            with self.subTest(config=config):
                self.assertIn("It needs the person's own words.", doc(config))

    def test_protected_paths_agent_names_tester_and_maintainer(self) -> None:
        text = doc({"approvals": {"protected_paths": {"approver": "agent"}}})
        section = text[text.index("## Protected paths"):]
        section = section[:section.index("\n## ", 5)]
        self.assertIn("A commit that changes a test has `Role: tester`", section)
        self.assertIn("another protected path has `Role: maintainer` and `Actor: agent`", section)

    def test_profile_approver_only_on_g1(self) -> None:
        self.assertEqual(approvals.problems({"approvals": {"g1": {"approver": "profile"}}}), [])
        self.assertTrue(approvals.problems({"approvals": {"g4": {"approver": "profile"}}}))

    def test_evidence_with_a_mapping_is_a_problem_and_does_not_raise(self) -> None:
        self.assertTrue(approvals.problems({"approvals": {"g2": {"approver": "agent", "evidence": [{"a": 1}]}}}))

    def test_default_generator_role_changes(self) -> None:
        self.assertEqual(sorted(approvals.roles({})["generator"]["may_change"]),
                         ["checks", "harness", "instructions", "specs"])

    def test_waivers_step_name_says_k6_waiver_stays_with_a_person(self) -> None:
        self.assertIn("K6 waiver stays with a person", approvals.STEP_NAMES["waivers"])
        text = doc({"approvals": {"waivers": {"approver": "agent"}}})
        self.assertIn("K6 waiver stays with a person", block(text))


class DefaultsTest(CoordinatorRulesCase):
    def test_no_keys_means_no_agent_steps_and_human_approvers(self) -> None:
        self.assertEqual(approvals.agent_steps({}), [])
        self.assertEqual(approvals.step({}, "g1")["approver"], "profile")
        for name in STEPS[1:]:
            self.assertEqual(approvals.step({}, name)["approver"], "human")
            self.assertEqual(approvals.step({}, name)["evidence"], [])

    def test_default_rules_file_has_no_roles_and_no_steps_section(self) -> None:
        text = self.rendered(version="1.11.0")
        self.assertNotIn("## Roles", text)
        self.assertNotIn("Steps that you may pass", text)
        self.assertIn(PERSON, text)
        self.assertIn(WAIVER, text)

    def test_default_problems_are_empty(self) -> None:
        self.assertEqual(approvals.problems({}), [])


class RolesTest(unittest.TestCase):
    def test_nine_default_roles(self) -> None:
        self.assertEqual(sorted(approvals.roles({})), sorted(ROLE_NAMES))

    def test_repo_entry_replaces_the_default(self) -> None:
        config = {"roles": {"tester": {"actor": "human", "may_change": ["tests", "specs"], "note": "x"}}}
        merged = approvals.roles(config)
        self.assertEqual(merged["tester"]["actor"], "human")
        self.assertEqual(merged["tester"]["may_change"], ["tests", "specs"])
        self.assertEqual(len(merged), 9)

    def test_bad_actor(self) -> None:
        self.assertTrue(approvals.problems({"roles": {"tester": {"actor": "robot"}}}))

    def test_bad_class(self) -> None:
        self.assertTrue(approvals.problems({"roles": {"tester": {"may_change": ["nothing"]}}}))

    def test_roles_not_a_mapping(self) -> None:
        self.assertTrue(approvals.problems({"roles": ["tester"]}))

    def test_entry_not_a_mapping(self) -> None:
        self.assertTrue(approvals.problems({"roles": {"tester": "any"}}))

    def test_implementer_may_not_change_a_protected_path(self) -> None:
        for cls in ["tests", "checks", "harness", "instructions", "specs", "all"]:
            with self.subTest(cls=cls):
                self.assertTrue(approvals.problems({"roles": {"implementer": {"may_change": [cls]}}}))

    def test_implementer_may_change_source(self) -> None:
        self.assertEqual(approvals.problems({"roles": {"implementer": {"may_change": ["source", "plans"]}}}), [])


class ApprovalsTest(unittest.TestCase):
    def test_g3_and_g5_are_rejected(self) -> None:
        for name in ("g3", "g5"):
            with self.subTest(name=name):
                self.assertTrue(approvals.problems({"approvals": {name: {"approver": "agent"}}}))

    def test_unknown_step(self) -> None:
        self.assertTrue(approvals.problems({"approvals": {"g9": {"approver": "agent"}}}))

    def test_check_is_for_g1_only(self) -> None:
        self.assertEqual(approvals.problems({"approvals": {"g1": {"approver": "check"}}}), [])
        self.assertTrue(approvals.problems({"approvals": {"g4": {"approver": "check"}}}))

    def test_bad_approver(self) -> None:
        self.assertTrue(approvals.problems({"approvals": {"g2": {"approver": "robot"}}}))

    def test_bad_evidence_name(self) -> None:
        self.assertTrue(approvals.problems({"approvals": {"g2": {"approver": "agent", "evidence": ["vibes"]}}}))

    def test_evidence_not_a_list(self) -> None:
        self.assertTrue(approvals.problems({"approvals": {"g2": {"approver": "agent",
                                                                  "evidence": "checks_pass"}}}))

    def test_approvals_not_a_mapping(self) -> None:
        self.assertTrue(approvals.problems({"approvals": ["g1"]}))

    def test_floor_evidence_for_each_agent_step(self) -> None:
        floor = {"g1": ["checks_pass"], "g2": ["checks_pass", "reviewer_report"],
                 "protected_paths": ["checks_pass", "reviewer_report", "human_review"],
                 "waivers": ["checks_pass", "reviewer_report", "confidence_high"]}
        for name, items in floor.items():
            with self.subTest(step=name):
                evidence = approvals.step({"approvals": {name: {"approver": "agent"}}}, name)["evidence"]
                self.assertEqual(sorted(evidence), sorted(items))

    def test_g4_floor_keeps_waiver_items_while_a_person_gives_waivers(self) -> None:
        for config in ({"approvals": {"g4": {"approver": "agent"}}},
                       {"approvals": {"g4": {"approver": "agent"}, "waivers": {"approver": "human"}}}):
            evidence = approvals.step(config, "g4")["evidence"]
            self.assertEqual(sorted(evidence), sorted(["checks_pass", "reviewer_report", "confidence_high",
                                                       "no_protected_path", "no_waiver", "under_size_limit"]))

    def test_g4_floor_drops_waiver_items_when_an_agent_gives_waivers(self) -> None:
        config = {"approvals": {"g4": {"approver": "agent"}, "waivers": {"approver": "agent"}}}
        evidence = approvals.step(config, "g4")["evidence"]
        self.assertNotIn("no_waiver", evidence)
        self.assertNotIn("under_size_limit", evidence)
        self.assertIn("no_protected_path", evidence)

    def test_extra_evidence_is_added_and_the_floor_stays(self) -> None:
        config = {"approvals": {"g2": {"approver": "agent", "evidence": ["human_review"]}}}
        evidence = approvals.step(config, "g2")["evidence"]
        self.assertEqual(sorted(evidence), ["checks_pass", "human_review", "reviewer_report"])

    def test_human_approver_has_no_evidence(self) -> None:
        self.assertEqual(approvals.step({"approvals": {"g2": {"approver": "human"}}}, "g2")["evidence"], [])

    def test_protected_paths_agent_needs_a_role_that_can_change_them(self) -> None:
        agent = {"approvals": {"protected_paths": {"approver": "agent"}}}
        self.assertEqual(approvals.problems(agent), [])  # the default maintainer
        no_role = {**agent, "roles": {"maintainer": {"actor": "human", "may_change": ["checks"]},
                                      "generator": {"actor": "any", "may_change": ["source"]}}}
        self.assertTrue(approvals.problems(no_role))


class RenderTest(CoordinatorRulesCase):
    def agent_config(self, *names: str) -> str:
        lines = "approvals:\n" + "".join(f"  {name}: {{approver: agent}}\n" for name in names)
        return lines

    def test_roles_key_alone_adds_the_table_only(self) -> None:
        text = self.rendered(version="1.11.0", extra="roles: {}\n")
        self.assertIn("## Roles", text)
        self.assertNotIn("Steps that you may pass", text)
        for name in ROLE_NAMES:
            self.assertIn(f"| `{name}` |", text)

    def test_agent_steps_section_lists_each_step_and_its_evidence(self) -> None:
        text = self.rendered(version="1.11.0", extra=self.agent_config("g1", "g2", "waivers"))
        self.assertIn("## Roles", text)
        for name in ROLE_NAMES:
            self.assertIn(f"| `{name}` |", text)
        steps = block(text)
        self.assertIn("G1 (ready)", steps)
        self.assertIn("G2 (plan approved)", steps)
        self.assertIn("waiver", steps.lower())
        self.assertNotIn("G4", steps)
        for item in ("checks_pass", "reviewer_report", "confidence_high"):
            self.assertIn(f"`{item}`", steps)

    def test_waivers_agent_removes_the_waiver_items_and_keeps_the_rest(self) -> None:
        text = self.rendered(version="1.11.0", extra=self.agent_config("waivers"))
        self.assertNotIn(WAIVER, text)
        self.assertNotIn("The PR has a size waiver.", text)
        self.assertIn(PERSON, text)
        self.assertIn("A push.", text)
        self.assertIn("Auto-merge.", text)
        self.assertIn("--no-verify", text)

    def test_protected_paths_agent_removes_its_item_and_names_the_maintainer_trailer(self) -> None:
        text = self.rendered(version="1.11.0", extra=self.agent_config("protected_paths"))
        own_words = text[text.index("## Approvals"):text.index("## Local checks")]
        self.assertNotIn(PERSON, own_words)
        self.assertIn(WAIVER, text)
        self.assertIn("A push.", text)
        self.assertIn("Auto-merge.", text)
        self.assertIn("--no-verify", text)
        self.assertIn("Role: maintainer", text)
        self.assertIn("Actor: agent", text)
        self.assertIn("human_review", block(text))

    def test_default_protected_section_has_no_maintainer_trailer(self) -> None:
        text = self.rendered(version="1.11.0")
        self.assertNotIn("Role: maintainer", text)


class CheckTest(CoordinatorRulesCase):
    def findings(self) -> list:
        return framework_check.check_config(self.root, FRAMEWORK)

    def test_stone_check_reports_an_invalid_approvals_value(self) -> None:
        self.configure(version="1.11.0", extra="approvals:\n  g3: {approver: agent}\n")
        self.assertTrue(any("approvals" in f.message for f in self.findings()))

    def test_stone_check_is_quiet_for_a_valid_approvals_value(self) -> None:
        self.configure(version="1.11.0", extra="approvals:\n  g2: {approver: agent}\n")
        self.render()
        self.assertFalse(any("approvals" in f.message for f in self.findings()))


if __name__ == "__main__":
    unittest.main()
