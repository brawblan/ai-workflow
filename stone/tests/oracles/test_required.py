"""Oracle for the required tests (K27): required.R1 of docs/testing-strategy.md."""

from __future__ import annotations

import unittest

import yaml

from . import BASE, CONFIG, REPO, Project

STRATEGY = "docs/testing-strategy.md"
APPROVED = """---
approved: 2026-12-01
---
## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| export.R1 | An export has each row. | unit |
| export.R2 | An export can fail. | end-to-end |
"""


# The rows of this repo. K27 does not guard the strategy, so this does. To add a row is free. To change or remove one
# means a change of this file, which needs the owner's yes.
ROWS = (
    '| guard.R1 | A change to an existing oracle fails, unless a commit records a yes for that path. A new oracle passes. | property |',
    '| guard.R2 | If the oracle guard cannot compare the branch with its base, it fails. | unit |',
    '| verify.R1 | A push of the current branch with a failing check is refused. A file that is not committed cannot make it pass. | end-to-end |',
    '| verify.R2 | A failed run removes the saved pass. A new commit or a new base does not use it. | unit |',
    '| verify.R3 | A slow check runs when its files change. Each slow check runs for a release. | unit |',
    '| required.R1 | With an approved strategy, a behavior with no test fails. Removal of the approval fails too. | end-to-end |',
    '| render.R1 | `stone render` does not replace or delete a file that a person changed, without `--force`. | end-to-end |',
    '| offload.R1 | `offload.sh` does not apply a patch that changes a protected path. | property |',
    '| release.R1 | The released `stone.pyz` gives the same results as the installed `stone`. | differential |',
    '| check.R1 | `check.sh` runs the oracle guard and the required tests. It runs each oracle unless only other docs changed. CI runs `check.sh`. | end-to-end |',
)


class ThisRepoTest(unittest.TestCase):
    def test_required_r1_this_repo_keeps_its_approved_behaviors(self) -> None:
        lines = (REPO / STRATEGY).read_text(encoding="utf-8").splitlines()
        for row in ROWS:
            self.assertIn(row, lines)
        self.assertRegex("\n".join(lines[:3]), r"\A---\napproved: \d{4}-\d{2}-\d{2}\n---\Z")

    def test_required_r1_this_repo_keeps_both_checks_on(self) -> None:
        config = yaml.safe_load((REPO / CONFIG).read_text(encoding="utf-8"))
        self.assertEqual(config.get("testing", "default"), "default")
        self.assertIn("stone/tests/oracles/", config["oracles"])
        self.assertIn("stone/tests/", config["paths"]["tests"])


class RequiredTest(unittest.TestCase):
    def setUp(self) -> None:
        self.project = Project(self, config=BASE + "paths: {tests: [tests/]}\n",
                               files={STRATEGY: APPROVED, "tests/a.py": "def test_export_r1(): pass\n",
                                      "tests/b.py": "def test_export_r2(): pass\n"})

    def assert_verify_fails(self, needle: str) -> None:
        self.project.commit()
        code, out = self.project.stone("verify")
        self.assertEqual(code, 1, out)
        self.assertIn(needle, out)

    def test_required_r1_each_behavior_needs_a_test(self) -> None:
        self.project.commit()
        code, out = self.project.stone("verify")
        self.assertEqual(code, 0, out)
        (self.project.root / "tests/b.py").unlink()
        self.assert_verify_fails("export.R2")
        self.project.write("src/b.py", "def test_export_r2(): pass\n")  # not under paths.tests
        self.assert_verify_fails("export.R2")

    def test_required_r1_the_approval_cannot_be_removed(self) -> None:
        for name, text in (("no date", APPROVED.replace("2026-12-01", "")), ("deleted", None)):
            with self.subTest(name):
                self.project.git("checkout", "-q", "-f", "-B", "work", "origin/dev")
                if text is None:
                    (self.project.root / STRATEGY).unlink()
                else:
                    self.project.write(STRATEGY, text)
                self.assert_verify_fails("approved strategy")


if __name__ == "__main__":
    unittest.main()
