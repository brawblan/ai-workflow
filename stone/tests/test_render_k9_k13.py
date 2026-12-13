"""Tests for the K9 and K13 command steps of the G3 workflow (D151).

A step renders only if a selected profile lists its check, the repo config has its command, and
framework_version is 1.12.0 or later. Both adapters must list the two steps in their registry.
"""

from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

from stone import render
from test_render_steps import BASE_COMMANDS, FRAMEWORK, TODAY, WORKFLOW

K13 = "K13 secret scan"
K9 = "K9 complexity caps"
COMMANDS = {"complexity": "radon cc -n C src/", "secrets": "gitleaks detect --redact"}
ADAPTERS = (("claude-code", "claude-5"), ("opencode", "opencode-default"))
CHECK_WARNING = re.compile(r"\bK(9|13)\b")


def config_for(framework_version: str, harness: str, model_profile: str,
               commands: dict[str, str]) -> str:
    """Return a repo config that lists single-ticket, with the given version, adapter, commands."""
    data: dict[str, Any] = {
        "framework_version": framework_version,
        "harness": harness,
        "model_profile": model_profile,
        "profiles": ["single-ticket"],
        "branches": {"integration": "dev", "main": "main"},
        "commands": {**BASE_COMMANDS, **commands},
        "paths": {"tests": ["tests/"], "checks": [".github/workflows/", ".cornerstone/checks/"],
                  "plans": "docs/plans/"},
        "owners": {"default": "octocat"},
    }
    return yaml.safe_dump(data, sort_keys=False)


def k9_k13_warnings(log: str) -> list[str]:
    """Return the warnings that name K9 or K13. Other warnings are out of scope."""
    return [line for line in log.splitlines()
            if line.startswith("warning:") and CHECK_WARNING.search(line)]


class RenderK9K13Test(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name) / "repo"
        (self.root / ".cornerstone").mkdir(parents=True)

    def tearDown(self) -> None:
        self.folder.cleanup()

    def render(self, text: str) -> tuple[render.Result, str]:
        (self.root / ".cornerstone" / "config.yaml").write_text(text, encoding="utf-8")
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            result = render.render(self.root, FRAMEWORK, today=TODAY)
        return result, log.getvalue()

    def steps(self) -> list[dict[str, Any]]:
        text = (self.root / WORKFLOW).read_text(encoding="utf-8")
        return yaml.safe_load(text)["jobs"]["checks"]["steps"]

    def step_names(self) -> list[str]:
        return [step.get("name", "") for step in self.steps()]

    def step(self, name: str) -> dict[str, Any]:
        found = [step for step in self.steps() if step.get("name") == name]
        self.assertEqual(len(found), 1, f"{name!r} in {self.step_names()}")
        return found[0]

    def test_both_steps_render_in_order_with_the_commands(self) -> None:
        result, log = self.render(config_for("1.12.0", "claude-code", "claude-5", COMMANDS))
        self.assertEqual(result.exit_code, 0)
        names = self.step_names()
        self.assertLess(names.index(K13), names.index(K9))
        for index, name in enumerate(names):
            if name.startswith("K4 "):
                self.assertLess(names.index(K9), index)
        self.assertEqual(self.step(K13)["run"], COMMANDS["secrets"])
        self.assertEqual(self.step(K9)["run"], COMMANDS["complexity"])
        self.assertEqual(k9_k13_warnings(log), [])

    def test_only_the_k9_step_renders_without_a_secrets_command(self) -> None:
        result, log = self.render(config_for("1.12.0", "claude-code", "claude-5",
                                             {"complexity": COMMANDS["complexity"]}))
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(self.step(K9)["run"], COMMANDS["complexity"])
        self.assertNotIn(K13, self.step_names())
        warnings = k9_k13_warnings(log)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("K13", warnings[0])
        self.assertIn("single-ticket", warnings[0])
        self.assertIn("commands.secrets", warnings[0])

    def test_an_empty_secrets_command_warns_and_skips_the_k13_step(self) -> None:
        result, log = self.render(config_for("1.12.0", "claude-code", "claude-5",
                                             {"complexity": COMMANDS["complexity"],
                                              "secrets": ""}))
        self.assertEqual(result.exit_code, 0)
        self.assertNotIn(K13, self.step_names())
        warnings = k9_k13_warnings(log)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("K13", warnings[0])
        self.assertIn("single-ticket", warnings[0])
        self.assertIn("commands.secrets", warnings[0])

    def test_framework_1_11_renders_neither_step_and_no_warning(self) -> None:
        result, log = self.render(config_for("1.11.0", "claude-code", "claude-5", COMMANDS))
        self.assertEqual(result.exit_code, 0)
        self.assertNotIn(K13, self.step_names())
        self.assertNotIn(K9, self.step_names())
        self.assertEqual(k9_k13_warnings(log), [])

    def test_both_adapters_render_the_steps_the_same_way(self) -> None:
        for harness, model_profile in ADAPTERS:
            with self.subTest(harness=harness):
                result, log = self.render(config_for("1.12.0", harness, model_profile, COMMANDS))
                self.assertEqual(result.exit_code, 0)
                self.assertEqual(self.step(K13)["run"], COMMANDS["secrets"])
                self.assertEqual(self.step(K9)["run"], COMMANDS["complexity"])
                self.assertLess(self.step_names().index(K13), self.step_names().index(K9))
                self.assertEqual(k9_k13_warnings(log), [])


class RegistryK9K13Test(unittest.TestCase):
    def test_both_adapters_list_k13_and_k9_in_ci_job_checks(self) -> None:
        expected = {"k13": ("K13 secret scan", "K13", "secrets"),
                    "k9": ("K9 complexity caps", "K9", "complexity")}
        for harness, _ in ADAPTERS:
            with self.subTest(harness=harness):
                path = FRAMEWORK / "adapters" / harness / "components.yaml"
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                entry = next(c for c in data["components"] if c["id"] == "ci-job.checks")
                steps = {step["id"]: step for step in entry["steps"]}
                for step_id, (name, check, command) in expected.items():
                    self.assertIn(step_id, steps)
                    self.assertEqual(steps[step_id]["name"], name)
                    self.assertEqual(steps[step_id]["when"], {"check": check})
                    self.assertEqual(steps[step_id]["command"], command)


if __name__ == "__main__":
    unittest.main()
