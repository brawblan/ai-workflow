"""Tests for the 1.8.0 defaults of the Claude Code adapter: the oracle step, and the
oracle tool note (D130, D131). Each test renders into a temp repo with the real framework folder."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import framework_check, oracle_tool, render

FRAMEWORK = Path(__file__).resolve().parents[2] / "framework"
CONFIG = ".cornerstone/config.yaml"
SETTINGS = ".claude/settings.json"
WORKFLOW = ".github/workflows/cornerstone-checks.yml"
BASE = """framework_version: "{version}"
harness: claude-code
model_profile: claude-5
profiles: [single-ticket]
branches: {{integration: dev, main: main}}
commands:
  install: pip install .
  test_unit: python -m unittest
  all_checks: make check
paths:
  tests: [tests/]
  checks: [.github/workflows/, .cornerstone/checks/]
  plans: docs/plans/
owners: {{default: octocat}}
"""


class DefaultOnCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".cornerstone").mkdir()

    def configure(self, version: str = "1.8.0", extra: str = "") -> None:
        (self.root / CONFIG).write_text(BASE.format(version=version) + extra, encoding="utf-8")

    def render(self) -> str:
        log = io.StringIO()
        with contextlib.redirect_stderr(log), contextlib.redirect_stdout(io.StringIO()):
            render.render(self.root, FRAMEWORK)
        return log.getvalue()

    def settings(self) -> dict:
        return json.loads((self.root / SETTINGS).read_text(encoding="utf-8"))

    def step_names(self) -> list[str]:
        data = yaml.safe_load((self.root / WORKFLOW).read_text(encoding="utf-8"))
        return [step.get("name", "") for step in data["jobs"]["checks"]["steps"]]


class OracleStepTest(DefaultOnCase):
    def test_the_step_runs_the_check_from_1_8_0(self) -> None:
        self.configure()
        self.render()
        self.assertIn("Oracles", self.step_names())
        self.assertIn("check-oracles", (self.root / WORKFLOW).read_text(encoding="utf-8"))

    def test_an_older_framework_version_has_no_step(self) -> None:
        self.configure("1.7.0")
        self.render()
        self.assertNotIn("Oracles", self.step_names())

    def test_none_has_no_step(self) -> None:
        self.configure(extra="oracles: none\n")
        self.render()
        self.assertNotIn("Oracles", self.step_names())

    def test_a_list_keeps_the_step(self) -> None:
        self.configure(extra="oracles: [tests/oracles/]\n")
        self.render()
        self.assertIn("Oracles", self.step_names())


class OracleToolNoteTest(DefaultOnCase):
    NOTE = "has no @tanstack/oracles"

    def package(self, data: dict) -> None:
        (self.root / "package.json").write_text(json.dumps(data), encoding="utf-8")

    def test_a_package_file_without_the_tool_gives_a_note(self) -> None:
        self.configure()
        self.package({"devDependencies": {}})
        log = self.render()
        self.assertIn(self.NOTE, log)
        self.assertIn("@tanstack/oracles@0.0.1", log)
        self.assertEqual(json.loads((self.root / "package.json").read_text(encoding="utf-8")),
                         {"devDependencies": {}})  # render does not edit the file

    def test_the_tool_in_dev_dependencies_gives_no_note(self) -> None:
        self.configure()
        self.package({"devDependencies": {"@tanstack/oracles": "0.0.1"}})
        self.assertNotIn(self.NOTE, self.render())

    def test_no_package_file_gives_no_note(self) -> None:
        self.configure()
        self.assertNotIn(self.NOTE, self.render())

    def test_none_gives_no_note(self) -> None:
        self.configure(extra="oracles: none\n")
        self.package({})
        self.assertNotIn(self.NOTE, self.render())

    def test_an_older_framework_version_gives_no_note(self) -> None:
        self.configure("1.7.0")
        self.package({})
        self.assertNotIn(self.NOTE, self.render())

    def test_a_broken_package_file_gives_no_note(self) -> None:
        registry = {"oracle_tool": {"package": "@tanstack/oracles", "version": "0.0.1",
                                    "manifest": "package.json",
                                    "dependency_keys": ["devDependencies"]}}
        (self.root / "package.json").write_text("{", encoding="utf-8")
        self.assertEqual(oracle_tool.missing_note(self.root, registry, {}), "")
        self.assertEqual(oracle_tool.missing_note(self.root, {}, {}), "")


if __name__ == "__main__":
    unittest.main()
