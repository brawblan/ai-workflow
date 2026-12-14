"""Tests that `stone check` accepts the `hook.pre-push` component with an empty eval (D157).

With framework_version 1.12.0 or later, render writes the manifest entry `hook.pre-push` with
`eval: ""`. The hook only runs `stone verify`, so it has no model and no eval plan (P5).
"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

from stone import framework_check, render
from test_render_steps import BASE_COMMANDS, FRAMEWORK, MANIFEST, TODAY

HOOK_ID = "hook.pre-push"
EVAL_TEXT = "eval plan"


def config_text(extra: dict[str, Any] | None = None) -> str:
    data: dict[str, Any] = {
        "framework_version": "1.12.0",
        "harness": "claude-code",
        "model_profile": "claude-5",
        "profiles": ["single-ticket"],
        "branches": {"integration": "dev", "main": "main"},
        "commands": dict(BASE_COMMANDS),
        "paths": {"tests": ["tests/"], "checks": [".github/workflows/", ".cornerstone/checks/"],
                  "plans": "docs/plans/"},
        "owners": {"default": "octocat"},
        **(extra or {}),
    }
    return yaml.safe_dump(data, sort_keys=False)


def entry(entry_id: str) -> dict[str, Any]:
    """Return a manifest entry with every field set, so only the eval plan can be a problem."""
    return {"id": entry_id, "kind": "hook", "eval": "", "owner": "octocat",
            "review_by": "2027-01-01", "models_tested": []}


class PrePushEvalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name) / "repo"
        (self.root / ".cornerstone").mkdir(parents=True)

    def tearDown(self) -> None:
        self.folder.cleanup()

    def render_and_check(self, text: str) -> list[str]:
        (self.root / ".cornerstone" / "config.yaml").write_text(text, encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            render.render(self.root, FRAMEWORK, today=TODAY)
        manifest = yaml.safe_load((self.root / MANIFEST).read_text(encoding="utf-8"))
        self.manifest_ids = [c["id"] for c in manifest["components"]]
        self.hook = next((c for c in manifest["components"] if c["id"] == HOOK_ID), None)
        findings = (framework_check.check_components(self.root, FRAMEWORK)
                    + framework_check.check_config(self.root, FRAMEWORK))
        return [f.as_text() for f in findings if f.severity == "error"]

    def test_check_passes_on_a_1_12_0_render(self) -> None:
        errors = self.render_and_check(config_text())
        self.assertIn(HOOK_ID, self.manifest_ids)
        self.assertEqual(self.hook["eval"], "")
        self.assertEqual([e for e in errors if HOOK_ID in e], [])
        self.assertEqual(errors, [])

    def test_check_passes_with_command_guard_ask(self) -> None:
        errors = self.render_and_check(config_text({"command_guard": "ask"}))
        self.assertIn(HOOK_ID, self.manifest_ids)
        self.assertEqual([e for e in errors if EVAL_TEXT in e], [])


class ComponentProblemsTest(unittest.TestCase):
    def test_pre_push_hook_needs_no_eval_plan(self) -> None:
        problems = framework_check.component_problems(entry(HOOK_ID), True)
        self.assertEqual([p for p in problems if EVAL_TEXT in p], [])
        self.assertEqual(problems, [])

    def test_other_hook_still_needs_an_eval_plan(self) -> None:
        problems = framework_check.component_problems(entry("hook.other"), True)
        self.assertEqual(len([p for p in problems if EVAL_TEXT in p]), 1)
        self.assertEqual(len(problems), 1)


if __name__ == "__main__":
    unittest.main()
