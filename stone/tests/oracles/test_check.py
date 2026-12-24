"""Oracle for the checks of this repo: check.R1 of docs/testing-strategy.md."""

from __future__ import annotations

import sys
import unittest

import yaml

from . import REPO, Project, environment, run


class CheckTest(unittest.TestCase):
    def script(self, failing: str = "", changed: tuple[str, ...] = ("stone/src/a.py",)) -> tuple[int, str]:
        """Run the check.sh of this repo in a temp repo with a change. Each tool only says that it ran."""
        project = Project(self, files={"check.sh": (REPO / "check.sh").read_text(), ".gitignore": "build/\n"})
        for tool in ("python", "pip", "stone", "mkdocs"):
            line = f'#!/bin/sh\necho "ran {tool} $*"\ncase "{tool} $*" in *"{failing or "nothing"}"*) exit 3;; esac\n'
            project.write(f"build/check-venv/bin/{tool}", line)
            (project.root / f"build/check-venv/bin/{tool}").chmod(0o755)
        for path in changed:
            project.write(path, "x = 1\n")
        return run(["bash", "check.sh", "origin/dev"], project.root)

    def test_check_r1_the_script_runs_the_guard_the_required_tests_and_the_tests(self) -> None:
        code, out = self.script()
        self.assertEqual(code, 0, out)
        for line in ("ran stone check-oracles --base origin/dev", "ran stone check-tests --base origin/dev",
                     "ran python -m unittest discover -q -s stone/tests"):
            self.assertIn(line, out.splitlines())

    def test_check_r1_docs_with_code_or_a_change_of_the_strategy_runs_the_tests(self) -> None:
        for changed in (("docs/a.md", "stone/src/a.py"), ("docs/testing-strategy.md",),
                        ("docs/a.md", "docs/testing-strategy.md")):
            with self.subTest(changed=changed):
                code, out = self.script(changed=changed)
                self.assertEqual(code, 0, out)
                self.assertIn("ran python -m unittest discover -q -s stone/tests", out.splitlines())

    def test_check_r1_a_failure_of_each_one_fails_the_script(self) -> None:
        for failing in ("check-oracles", "check-tests", "discover -q -s stone/tests"):
            with self.subTest(failing=failing):
                code, out = self.script(failing)
                self.assertNotEqual(code, 0, out)

    def test_check_r1_the_test_run_finds_each_oracle(self) -> None:
        listing = ("import unittest\n"
                   "def names(suite):\n"
                   "    for item in suite:\n"
                   "        yield from names(item) if isinstance(item, unittest.TestSuite) else [item.id()]\n"
                   "print('\\n'.join(names(unittest.defaultTestLoader.discover('stone/tests'))))\n")
        code, out = run([sys.executable, "-c", listing], REPO, environment())
        self.assertEqual(code, 0, out)
        for path in (REPO / "stone/tests/oracles").rglob("test*.py"):
            module = ".".join(path.relative_to(REPO / "stone/tests").with_suffix("").parts)
            self.assertIn(f"\n{module}.", f"\n{out}", f"the test run does not find {path.name}")

    def test_check_r1_ci_runs_the_script_for_each_ready_pr(self) -> None:
        flow = yaml.safe_load((REPO / ".github/workflows/stone.yml").read_text())
        pulls = flow[True]["pull_request"]  # YAML 1.1 reads the key `on` as true
        self.assertEqual(set(pulls), {"types"})  # no filter on branches or paths
        self.assertTrue({"opened", "synchronize", "ready_for_review"} <= set(pulls["types"]))
        job = flow["jobs"]["stone"]
        self.assertEqual(job["if"], "github.event.pull_request.draft == false")
        self.assertNotIn("continue-on-error", job)
        steps = [step for step in job["steps"] if step.get("run") == 'bash check.sh "origin/${BASE_REF}"']
        self.assertEqual(len(steps), 1)
        self.assertEqual(set(steps[0]), {"name", "env", "run"})


if __name__ == "__main__":
    unittest.main()
