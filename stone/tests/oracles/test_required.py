"""Oracle for the required tests (K27): required.R1 of docs/testing-strategy.md."""

from __future__ import annotations

import unittest

from .support import BASE, Project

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
