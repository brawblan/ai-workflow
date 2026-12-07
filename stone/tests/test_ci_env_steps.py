"""D134: the optional `ci.env_steps` key names the command steps that get ci.env and ci.secrets."""

import contextlib
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import framework_check, render
from test_render import CONFIG, FRAMEWORK

WORKFLOW = ".github/workflows/cornerstone-checks.yml"
# A profile with the K4, K5, and K8 command steps, and their commands.
BASE = CONFIG.replace("profiles: [single-ticket]", "profiles: [full-project]").replace(
    "  all_checks: make check\n",
    "  all_checks: make check\n  test_integration: make integration\n"
    "  test_acceptance: make acceptance\n  architecture: make arch\n")
SECRET = "${{ secrets.API_KEY }}"


class CiEnvStepsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / ".cornerstone").mkdir()

    def tearDown(self) -> None:
        self.folder.cleanup()

    def write(self, extra: str) -> None:
        (self.root / ".cornerstone" / "config.yaml").write_text(BASE + extra, encoding="utf-8")

    def steps(self, extra: str) -> dict[str, dict]:
        self.write(extra)
        with contextlib.redirect_stderr(io.StringIO()):
            render.render(self.root, FRAMEWORK, today=dt.date(2026, 10, 17))
        text = (self.root / WORKFLOW).read_text(encoding="utf-8")
        steps = yaml.safe_load(text)["jobs"]["checks"]["steps"]
        return {step["name"]: step for step in steps if "name" in step}

    def findings(self, extra: str) -> list[str]:
        self.write(extra)
        return [str(f) for f in framework_check.check_config(self.root, FRAMEWORK)]

    def command_steps(self, steps: dict[str, dict]) -> list[dict]:
        return [step for name, step in steps.items()
                if name.startswith(("K4 ", "K5 ", "K8 ")) and "run" in step]

    def test_without_the_key_only_all_checks_gets_the_env(self) -> None:
        steps = self.steps("ci: {secrets: [API_KEY]}\n")
        self.assertEqual(steps["All checks"]["env"], {"API_KEY": SECRET})
        command_steps = self.command_steps(steps)
        self.assertTrue(command_steps)
        for step in command_steps:
            self.assertNotIn("env", step)

    def test_a_listed_command_step_gets_the_env_and_all_checks_does_not(self) -> None:
        steps = self.steps("ci: {secrets: [API_KEY], env: {WORKERS: 3}, "
                           "env_steps: [test_acceptance]}\n")
        self.assertNotIn("env", steps["All checks"])
        k5 = next(step for name, step in steps.items() if name.startswith("K5 "))
        self.assertEqual(k5["env"], {"WORKERS": "3", "API_KEY": SECRET})
        k8 = next(step for name, step in steps.items() if name.startswith("K8 "))
        self.assertNotIn("env", k8)

    def test_all_checks_in_the_list_keeps_its_env(self) -> None:
        steps = self.steps("ci: {secrets: [API_KEY], env_steps: [all_checks, test_integration]}\n")
        self.assertEqual(steps["All checks"]["env"], {"API_KEY": SECRET})
        k4 = next(step for name, step in steps.items() if name.startswith("K4 "))
        self.assertEqual(k4["env"], {"API_KEY": SECRET})

    def test_a_wrong_value_gives_one_finding_and_stops_render(self) -> None:
        for value in ("[]", "all_checks", "[deploy]", "[3]"):
            with self.subTest(value=value):
                found = self.findings(f"ci: {{env_steps: {value}}}\n")
                self.assertEqual(len(found), 1, found)
                self.assertIn("'ci.env_steps' must be a list of command names", found[0])
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(render.RenderError):
                        render.render(self.root, FRAMEWORK, today=dt.date(2026, 10, 17))


if __name__ == "__main__":
    unittest.main()
