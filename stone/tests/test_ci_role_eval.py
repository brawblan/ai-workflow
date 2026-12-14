"""Tests that `stone check` accepts the CI copy of a role with an empty eval (D161).

The OpenCode adapter renders `role-ci.shaper` (kind `role`, `eval: ""`) for the profile
single-ticket. The CI copy has the text of the role, and the eval of the role covers it (P5).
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

CI_ID = "role-ci.shaper"
EVAL_TEXT = "eval plan"


def config_text() -> str:
    data: dict[str, Any] = {
        "framework_version": "1.12.2",
        "harness": "opencode",
        "model_profile": "opencode-default",
        "profiles": ["single-ticket"],
        "branches": {"integration": "dev", "main": "main"},
        "commands": dict(BASE_COMMANDS),
        "paths": {"tests": ["tests/"], "checks": [".github/workflows/", ".cornerstone/checks/"],
                  "plans": "docs/plans/"},
        "owners": {"default": "octocat"},
    }
    return yaml.safe_dump(data, sort_keys=False)


def entry(entry_id: str) -> dict[str, Any]:
    """Return a manifest entry with every field set, so only the eval plan can be a problem."""
    return {"id": entry_id, "kind": "role", "eval": "", "owner": "octocat",
            "review_by": "2027-01-01", "models_tested": []}


class CiRoleRenderTest(unittest.TestCase):
    def test_check_passes_on_an_opencode_single_ticket_render(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "repo"
            (root / ".cornerstone").mkdir(parents=True)
            (root / ".cornerstone" / "config.yaml").write_text(config_text(), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                render.render(root, FRAMEWORK, today=TODAY)
            manifest = yaml.safe_load((root / MANIFEST).read_text(encoding="utf-8"))
            ci = next((c for c in manifest["components"] if c["id"] == CI_ID), None)
            findings = (framework_check.check_components(root, FRAMEWORK)
                        + framework_check.check_config(root, FRAMEWORK))
            errors = [f.as_text() for f in findings if f.severity == "error"]
        self.assertIsNotNone(ci)
        self.assertEqual(ci["eval"], "")
        self.assertEqual([e for e in errors if EVAL_TEXT in e], [])
        self.assertEqual(errors, [])


class ComponentProblemsTest(unittest.TestCase):
    def test_ci_role_needs_no_eval_plan(self) -> None:
        problems = framework_check.component_problems(entry("role-ci.investigator"), True)
        self.assertEqual([p for p in problems if EVAL_TEXT in p], [])
        self.assertEqual(problems, [])

    def test_other_role_ids_still_need_an_eval_plan(self) -> None:
        for entry_id in ("role.shaper", "role-cix.shaper", "role.ci.shaper"):
            with self.subTest(entry_id=entry_id):
                problems = framework_check.component_problems(entry(entry_id), True)
                self.assertEqual(len([p for p in problems if EVAL_TEXT in p]), 1)
                self.assertEqual(len(problems), 1)


if __name__ == "__main__":
    unittest.main()
