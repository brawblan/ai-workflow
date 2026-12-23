"""Tests for one yes: from framework_version 1.13.0 an agent passes g4, protected_paths, waivers (D162)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stone import approvals
import test_approval_check as tac
import test_coordinator_rules as tcr
import test_run_plan as trp

NEW = {"framework_version": "1.13.0"}
OLD = {"framework_version": "1.12.0"}
HUMAN = {"approvals": {name: {"approver": "human"} for name in ("g4", "protected_paths", "waivers")}}
HOOK = ".cornerstone/hooks/protect-paths.py"


def cfg(base: dict, **extra: object) -> dict:
    return {**base, **extra}


def approver(config: dict, name: str) -> str:
    return approvals.step(config, name)["approver"]


class DefaultsTest(unittest.TestCase):
    def test_r1_defaults_from_1_13_0(self) -> None:
        for name in ("g4", "protected_paths", "waivers"):
            self.assertEqual(approver(NEW, name), "agent", name)
            self.assertEqual(approver(OLD, name), "human", name)
        self.assertEqual(approver(NEW, "g2"), "human")
        self.assertEqual(approver(cfg({"framework_version": "1.14.2"}), "g4"), "agent")

    def test_r1_explicit_human_wins(self) -> None:
        self.assertEqual(approver(cfg(NEW, **HUMAN), "g4"), "human")
        self.assertEqual(approver(cfg(NEW, approvals={"g4": {"approver": "human"}}), "waivers"), "agent")

    def test_r2_floor(self) -> None:
        self.assertEqual(approvals.step(NEW, "g4")["evidence"], ["checks_pass", "reviewer_report", "no_oracle_change"])
        self.assertEqual(approvals.step(NEW, "waivers")["evidence"], ["checks_pass", "reviewer_report"])
        self.assertEqual(approvals.step(NEW, "protected_paths")["evidence"], ["checks_pass", "reviewer_report"])
        both = approvals.step(cfg(NEW, approvals={"protected_paths": {"approver": "human"},
                                                  "waivers": {"approver": "human"}}), "g4")["evidence"]
        for item in ("no_oracle_change", "no_protected_path", "no_waiver", "under_size_limit"):
            self.assertIn(item, both)
        only = approvals.step(cfg(NEW, approvals={"protected_paths": {"approver": "human"}}), "g4")["evidence"]
        self.assertIn("no_protected_path", only)
        self.assertNotIn("no_waiver", only)

    def test_r2_old_version_floor_unchanged(self) -> None:
        evidence = approvals.step(cfg(OLD, approvals={"g4": {"approver": "agent"}}), "g4")["evidence"]
        self.assertNotIn("no_oracle_change", evidence)
        self.assertIn("no_protected_path", evidence)

    def test_r4_no_codeowners_without_human_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(approvals.codeowners_problems(Path(tmp), NEW), [])
            human = cfg(NEW, approvals={"protected_paths": {"approver": "agent", "evidence": ["human_review"]}})
            self.assertTrue(approvals.codeowners_problems(Path(tmp), human))


class OracleEvidenceTest(tac.RepoItemTest):
    def setUp(self) -> None:
        super().setUp()
        self.configure("approvals:\n  g4: {approver: agent, evidence: [no_oracle_change]}\n")
        (self.root / "tests/oracles").mkdir(parents=True)
        (self.root / "tests/oracles/a.yaml").write_text("a: 1\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "oracle")
        self.git("branch", "-f", "dev", "HEAD")

    def test_r3_new_oracle_passes(self) -> None:
        self.change("tests/oracles/b.yaml")
        self.assertTrue(self.row("no_oracle_change").startswith("ok"))

    def test_r3_edit_delete_rename_fail(self) -> None:
        self.change("tests/oracles/a.yaml", 3)
        self.assertTrue(self.row("no_oracle_change").startswith("FAIL"))
        self.git("reset", "-q", "--hard", "dev")
        self.git("rm", "-q", "tests/oracles/a.yaml")
        self.git("commit", "-q", "-m", "rm")
        self.assertTrue(self.row("no_oracle_change").startswith("FAIL"))
        self.git("reset", "-q", "--hard", "dev")
        self.git("mv", "tests/oracles/a.yaml", "src_a.yaml")
        self.git("commit", "-q", "-m", "mv")
        self.assertTrue(self.row("no_oracle_change").startswith("FAIL"))

    def test_r3_dropping_the_folder_fails(self) -> None:
        for value in ("none", "[other/]"):
            self.git("reset", "-q", "--hard", "dev")
            path = self.root / ".cornerstone/config.yaml"
            path.write_text(path.read_text(encoding="utf-8") + f"oracles: {value}\n", encoding="utf-8")
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "drop")
            self.assertTrue(self.row("no_oracle_change").startswith("FAIL"), value)

    def test_r3_unrelated_change_passes(self) -> None:
        self.change("src/x.py")
        self.assertTrue(self.row("no_oracle_change").startswith("ok"))


class RulesTest(tcr.CoordinatorRulesCase):
    def test_r5_approvals_section_and_trailers(self) -> None:
        text = self.rendered(version="1.13.0")
        self.assertIn("The person says yes once", text)
        self.assertIn("Do not ask again.", text)
        self.assertIn("stone approval g4", text)
        self.assertIn("Review findings", text)
        self.assertIn("Role: tester", text)
        self.assertIn("Role: maintainer", text)
        self.assertIn("You do not need the person", text)

    def test_r5_human_g4_says_person_approves_before_merge(self) -> None:
        text = self.rendered(version="1.13.0", extra="approvals:\n  g4: {approver: human}\n")
        self.assertIn("The person approves the PR before the merge.", text)
        self.assertNotIn("Do not ask again.", text)

    def test_r5_old_version_unchanged(self) -> None:
        text = self.rendered(version="1.12.0")
        self.assertNotIn("The person says yes once", text)
        self.assertIn("7. Merge the PR after the checks pass.", text)

    def hook(self, version: str, extra: str = "") -> Path:
        self.configure(version=version, extra=extra)
        self.render()
        return self.root / HOOK

    def edit(self, hook: Path, role: str | None) -> int:
        target = self.root / "spec-tests/test_a.py"
        event = {"tool_input": {"file_path": str(target)}, "cwd": str(self.root)}
        if role:
            event["agent_type"] = role
        env = {"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(self.root)}
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        return subprocess.run([sys.executable, str(hook)], input=json.dumps(event), env=env,
                              capture_output=True, text=True).returncode

    def test_r6_hook_allows_no_role_but_blocks_implementer(self) -> None:
        hook = self.hook("1.13.0")
        self.assertEqual(self.edit(hook, None), 0)
        self.assertEqual(self.edit(hook, "implementer"), 2)

    def test_r6_human_protected_paths_blocks_no_role(self) -> None:
        hook = self.hook("1.13.0", "approvals:\n  protected_paths: {approver: human}\n")
        self.assertEqual(self.edit(hook, None), 2)

    def test_r6_old_version_blocks_no_role(self) -> None:
        self.assertEqual(self.edit(self.hook("1.12.0"), None), 2)


class RunTest(trp.CommandTest):
    def conf(self, version: str, extra: str = "") -> None:
        (self.root / ".cornerstone").mkdir(exist_ok=True)
        (self.root / ".cornerstone/config.yaml").write_text(
            tac.BASE.replace("1.10.0", version) + extra, encoding="utf-8")

    def test_r7_g4_agent_has_no_pause(self) -> None:
        self.conf("1.13.0")
        _, out = self.run_it("single-ticket", "t1", "--dry-run")
        self.assertIn("no pause: an agent passes it", out)

    def test_r7_g4_human_or_old_keeps_pause(self) -> None:
        for version, extra in (("1.12.0", ""), ("1.13.0", "approvals:\n  g4: {approver: human}\n")):
            self.conf(version, extra)
            _, out = self.run_it("single-ticket", "t1", "--dry-run")
            self.assertNotIn("no pause: an agent passes it", out)
            self.assertIn("pause: a person decides", out)

    def test_r7_dry_run_without_config_file(self) -> None:
        code, out = self.run_it("single-ticket", "t1", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("pause: a person decides", out)


if __name__ == "__main__":
    unittest.main()
