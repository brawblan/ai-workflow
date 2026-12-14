"""Tests for `stone check-host` (D144): the reading of branch protection and rulesets, the checks for the branches,
the tag rules, and the CODEOWNERS file, and the report in warning and strict mode. A fake runner answers for `gh`."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from stone import cli, host_check

REPO = "acme/tools"
LEGACY = {"required_status_checks": {"contexts": ["checks", "stone"]},
          "required_pull_request_reviews": {"require_code_owner_reviews": True}}
RULES = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "checks"}]}},
         {"type": "pull_request", "parameters": {"require_code_owner_review": False}}]
INCLUDE = {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}}
FIXED = {"id": 1, "target": "tag", "enforcement": "active", "conditions": INCLUDE, "bypass_actors": [],
         "rules": [{"type": "update"}, {"type": "deletion"}, {"type": "non_fast_forward"}]}
CREATE = {"id": 2, "target": "tag", "enforcement": "active", "conditions": INCLUDE,
          "bypass_actors": [{"actor_id": 5}], "rules": [{"type": "creation"}]}
Answers = dict[tuple[str, ...], tuple[int, str]]


def listing(*rulesets: dict) -> str:
    return json.dumps([{"id": item["id"], "target": item["target"], "enforcement": item["enforcement"]}
                       for item in rulesets])


class FakeRunner:
    """Answer each `gh` call by the longest matching prefix. Record the calls."""

    def __init__(self, answers: Answers) -> None:
        self.answers, self.calls = answers, []

    def __call__(self, command: list[str]) -> tuple[int, str]:
        self.calls.append(command)
        prefixes = [prefix for prefix in self.answers if tuple(command[:len(prefix)]) == prefix]
        return self.answers[max(prefixes, key=len)] if prefixes else (1, "no fake")


def host(**changes: tuple[int, str]) -> Answers:
    """Return answers of a well set up host. Each change replaces one answer, by its API path."""
    base: Answers = {
        ("gh", "repo", "view"): (0, f"{REPO}\n"),
        ("gh", "api", f"repos/{REPO}/branches/main/protection"): (0, json.dumps(LEGACY)),
        ("gh", "api", f"repos/{REPO}/branches/dev/protection"): (0, json.dumps(LEGACY)),
        ("gh", "api", f"repos/{REPO}/rules/branches/main"): (0, "[]"),
        ("gh", "api", f"repos/{REPO}/rules/branches/dev"): (0, "[]"),
        ("gh", "api", f"repos/{REPO}/rulesets"): (0, listing(FIXED, CREATE)),
        ("gh", "api", f"repos/{REPO}/rulesets/1"): (0, json.dumps(FIXED)),
        ("gh", "api", f"repos/{REPO}/rulesets/2"): (0, json.dumps(CREATE)),
    }
    base.update({("gh", "api", f"repos/{REPO}/{path}"): answer for path, answer in changes.items()})
    return base


class ProtectionTest(unittest.TestCase):
    def read(self, legacy: tuple[int, str], rules: tuple[int, str]) -> host_check.Protection:
        fake = FakeRunner({("gh", "api", f"repos/{REPO}/branches/dev/protection"): legacy,
                           ("gh", "api", f"repos/{REPO}/rules/branches/dev"): rules})
        return host_check.read_protection(fake, REPO, "dev")

    def test_branch_protection_gives_checks_and_review(self) -> None:
        found = self.read((0, json.dumps(LEGACY)), (0, "[]"))
        self.assertEqual((found.found, found.contexts, found.review, found.code_owner_review),
                         (True, {"checks", "stone"}, True, True))

    def test_rulesets_give_checks_and_review(self) -> None:
        found = self.read((1, "HTTP 404: Branch not protected"), (0, json.dumps(RULES)))
        self.assertEqual((found.found, found.contexts, found.review, found.code_owner_review),
                         (True, {"checks"}, True, False))

    def test_both_sources_are_merged(self) -> None:
        found = self.read((0, json.dumps({"required_status_checks": {"checks": [{"context": "stone"}]}})),
                          (0, json.dumps(RULES)))
        self.assertEqual(found.contexts, {"checks", "stone"})

    def test_no_protection_and_no_rules_gives_nothing(self) -> None:
        found = self.read((1, "HTTP 404"), (0, "[]"))
        self.assertEqual((found.found, found.contexts, found.review), (False, set(), False))


class BranchChecksTest(unittest.TestCase):
    def test_a_good_branch_passes(self) -> None:
        found = host_check.Protection(True, {"checks"}, True, True)
        checks = host_check.branch_checks("dev", found, owners=True)
        self.assertTrue(all(check.ok for check in checks))

    def test_an_open_branch_fails_each_check_with_a_fix(self) -> None:
        checks = host_check.branch_checks("dev", host_check.Protection(), owners=False)
        self.assertEqual([check.ok for check in checks], [False, False, False])
        self.assertTrue(all("dev" in check.fix for check in checks))

    def test_with_a_codeowners_file_a_plain_review_is_not_enough(self) -> None:
        found = host_check.Protection(True, {"checks"}, review=True, code_owner_review=False)
        self.assertFalse(host_check.branch_checks("dev", found, owners=True)[2].ok)
        self.assertTrue(host_check.branch_checks("dev", found, owners=False)[2].ok)


class TagChecksTest(unittest.TestCase):
    def results(self, **changes: tuple[int, str]) -> list[bool]:
        return [check.ok for check in host_check.tag_checks(FakeRunner(host(**changes)), REPO)]

    def test_both_rulesets_pass(self) -> None:
        self.assertEqual(self.results(), [True, True])

    def test_no_ruleset_fails_both(self) -> None:
        self.assertEqual(self.results(rulesets=(0, "[]")), [False, False])

    def test_gh_failure_fails_both(self) -> None:
        self.assertEqual(self.results(rulesets=(1, "HTTP 403")), [False, False])

    def test_a_bypass_actor_on_the_fixed_ruleset_fails(self) -> None:
        bypass = {**FIXED, "bypass_actors": [{"actor_id": 5}]}
        self.assertEqual(self.results(**{"rulesets/1": (0, json.dumps(bypass))}), [False, True])

    def test_an_inactive_ruleset_is_ignored(self) -> None:
        off = {**CREATE, "enforcement": "disabled"}
        self.assertEqual(self.results(rulesets=(0, listing(FIXED, off))), [True, False])

    def test_a_ruleset_for_other_tags_does_not_count(self) -> None:
        other = {**FIXED, "conditions": {"ref_name": {"include": ["refs/tags/old-*"]}}}
        self.assertEqual(self.results(**{"rulesets/1": (0, json.dumps(other))}), [False, True])

    def test_a_ruleset_for_all_tags_counts(self) -> None:
        wide = {**FIXED, "conditions": {"ref_name": {"include": ["~ALL"]}}}
        self.assertEqual(self.results(**{"rulesets/1": (0, json.dumps(wide))}), [True, True])


class ScratchRepoTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / ".cornerstone").mkdir()
        (self.root / ".cornerstone" / "config.yaml").write_text(
            "branches: {integration: dev, main: main}\npaths: {tests: [tests/], checks: [.github/workflows/]}\n",
            encoding="utf-8")

    def write_owners(self, text: str) -> None:
        (self.root / ".github").mkdir(exist_ok=True)
        (self.root / ".github" / "CODEOWNERS").write_text(text, encoding="utf-8")

    def run_host(self, fake: FakeRunner, strict: bool = False) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = host_check.check_host(self.root, strict, runner=fake)
        return code, out.getvalue()


class CodeownersTest(ScratchRepoTest):
    def checks(self) -> tuple[list[bool], bool]:
        config = {"paths": {"tests": ["tests/"], "checks": [".github/workflows/"]}}
        checks, has = host_check.codeowners_checks(self.root, config)
        return [check.ok for check in checks], has

    def test_no_file_fails(self) -> None:
        self.assertEqual(self.checks(), ([False], False))

    def test_a_rule_for_each_protected_path_passes(self) -> None:
        self.write_owners("tests/ @acme\n.github/workflows/ @acme\n.cornerstone/ @acme\n")
        self.assertEqual(self.checks(), ([True, True], True))

    def test_a_missing_rule_fails_and_the_fix_names_it(self) -> None:
        self.write_owners("# owners\ntests/ @acme\n.cornerstone/ @acme\n")
        config = {"paths": {"tests": ["tests/"], "checks": [".github/workflows/"]}}
        checks, has = host_check.codeowners_checks(self.root, config)
        self.assertTrue(has)
        self.assertFalse(checks[1].ok)
        self.assertIn(".github/workflows/", checks[1].fix)


class ReportTest(ScratchRepoTest):
    def test_a_good_host_passes_in_both_modes(self) -> None:
        self.write_owners("tests/ @acme\n.github/workflows/ @acme\n.cornerstone/ @acme\n")
        for strict in (False, True):
            code, out = self.run_host(FakeRunner(host()), strict)
            self.assertEqual(code, 0)
            self.assertNotIn("WARN", out)
            self.assertNotIn("FAIL", out)

    def test_a_missing_setting_is_a_warning_with_exit_0(self) -> None:
        code, out = self.run_host(FakeRunner(host()))
        self.assertEqual(code, 0)
        self.assertIn("WARN CODEOWNERS file exists", out)
        self.assertIn("fix: Add a .github/CODEOWNERS", out)
        self.assertIn("1 warning(s)", out)

    def test_strict_mode_fails_with_exit_1(self) -> None:
        code, out = self.run_host(FakeRunner(host()), strict=True)
        self.assertEqual(code, 1)
        self.assertIn("FAIL CODEOWNERS file exists", out)

    def test_both_branches_are_read(self) -> None:
        fake = FakeRunner(host())
        self.run_host(fake)
        paths = {call[2] for call in fake.calls if len(call) > 2}
        self.assertIn(f"repos/{REPO}/branches/main/protection", paths)
        self.assertIn(f"repos/{REPO}/branches/dev/protection", paths)

    def test_it_only_reads(self) -> None:
        fake = FakeRunner(host())
        self.run_host(fake)
        self.assertTrue(all(call[:2] == ["gh", "api"] or call[:3] == ["gh", "repo", "view"] for call in fake.calls))
        self.assertFalse(any("-X" in call or "--method" in call or "--input" in call for call in fake.calls))

    def test_without_an_integration_branch_only_main_is_read(self) -> None:
        (self.root / ".cornerstone" / "config.yaml").write_text("branches: {main: main}\n", encoding="utf-8")
        fake = FakeRunner(host())
        self.run_host(fake)
        self.assertFalse(any("branches/dev" in " ".join(call) for call in fake.calls))


class CliTest(ScratchRepoTest):
    def run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["check-host", "--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def test_no_config_exits_with_2(self) -> None:
        (self.root / ".cornerstone" / "config.yaml").unlink()
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("stone check-host:", err)

    def test_a_missing_gh_exits_with_2_and_names_the_fix(self) -> None:
        original = host_check.make_runner
        host_check.make_runner = lambda root: FakeRunner({("gh", "repo", "view"): (127, "gh: command not found.")})
        self.addCleanup(setattr, host_check, "make_runner", original)
        code, _, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("gh auth status", err)


if __name__ == "__main__":
    unittest.main()
