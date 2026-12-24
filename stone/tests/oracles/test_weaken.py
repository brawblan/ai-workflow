"""Oracle for the ways to weaken the check: guard.R3 of docs/testing-strategy.md."""

from __future__ import annotations

import unittest

from . import BASE, CONFIG, Project

STRATEGY = "docs/testing-strategy.md"
WEB = "  - {run: echo web, paths: [web/, api/]}\n"
DB = "  - {run: echo db, paths: [db/]}\n"
FULL = BASE + "docs_check: echo docs\nslow_checks:\n" + WEB
CHECK = "check: sh check.sh\n"


def strategy(*ids: str, approved: str = "2026-12-24") -> str:
    rows = "".join(f"| {req} | It keeps each row. | unit |\n" for req in ids)
    return (f"---\napproved: {approved}\n---\n# Testing strategy\n\n## Required behavior\n\n"
            f"| ID | Behavior | Test type |\n| --- | --- | --- |\n{rows}")


class WeakenTest(unittest.TestCase):
    def project(self, config: str = FULL, text: str = "") -> Project:
        return Project(self, config=config, files={STRATEGY: text or strategy("export.R1", "export.R2")})

    def guard_after(self, project: Project, path: str, text: str, trailer: str = "") -> tuple[int, str]:
        """Commit one change of one file on a new branch, and run the guard."""
        project.git("checkout", "-q", "-f", "-B", "work", "origin/dev")
        project.write(path, text)
        project.commit(f"chore: change\n\n{trailer}")
        return project.stone("check-oracles", "--base", "origin/dev")

    def expect(self, project: Project, path: str, cases: dict[str, str], fails: bool) -> None:
        for name, text in cases.items():
            with self.subTest(name):
                code, out = self.guard_after(project, path, text)
                self.assertEqual(code, 1 if fails else 0, out)
                if fails:
                    self.assertIn(path, out)
                    code, out = self.guard_after(project, path, text,
                                                 f'Oracle-change: {path} The owner said "change it".')
                    self.assertEqual(code, 0, out)

    def test_guard_r3_a_weaker_check_needs_a_yes(self) -> None:
        self.expect(self.project(), CONFIG, {
            "another check": FULL.replace(CHECK, "check: 'true'\n"),
            "a longer check": FULL.replace(CHECK, "check: sh check.sh && echo more\n"),
            "another docs check": FULL.replace("echo docs", "'true'"),
            "no docs check": FULL.replace("docs_check: echo docs\n", ""),
            "no slow checks": BASE + "docs_check: echo docs\n",
            "another slow command": FULL.replace("echo web", "'true'"),
            "a slow path less": FULL.replace("[web/, api/]", "[web/]"),
            "testing off": FULL + "testing: none\n",
        }, fails=True)

    def test_guard_r3_a_stronger_or_other_config_passes(self) -> None:
        self.expect(self.project(), CONFIG, {
            "a new slow check": FULL + DB,
            "a slow path more": FULL.replace("[web/, api/]", "[api/, web/, e2e/]"),
            "a comment": "# why\n" + FULL,
            "another key": FULL + "hosts: [claude-code]\n",
        }, fails=False)
        self.expect(self.project(config=BASE), CONFIG, {"a first docs check": BASE + "docs_check: echo docs\n"},
                    fails=False)

    def test_guard_r3_a_removed_row_needs_a_yes(self) -> None:
        self.expect(self.project(), STRATEGY, {
            "one row less": strategy("export.R1"),
            "a new ID for a row": strategy("export.R1", "export.R3"),
        }, fails=True)
        self.expect(self.project(), STRATEGY, {"a row more": strategy("export.R1", "export.R2", "export.R3")},
                    fails=False)

    def test_guard_r3_a_strategy_with_no_yes_yet_can_change(self) -> None:
        project = self.project(text=strategy("export.R1", "export.R2", approved=""))
        self.expect(project, STRATEGY, {"one row less": strategy("export.R1", approved="")}, fails=False)

    def test_guard_r3_a_branch_can_approve_a_draft_with_fewer_rows(self) -> None:
        project = self.project(text=strategy("export.R1", "export.R2", approved=""))
        self.expect(project, STRATEGY, {"approved, one row less": strategy("export.R1")}, fails=False)

    def test_guard_r3_rows_are_free_while_the_tests_are_off(self) -> None:
        project = self.project(config=FULL + "testing: none\n")
        self.expect(project, STRATEGY, {"one row less": strategy("export.R1")}, fails=False)
        self.expect(project, CONFIG, {"still off": FULL + "testing: none\nhosts: [claude-code]\n"}, fails=False)

    def test_guard_r3_a_base_with_a_bad_slow_check_can_be_repaired(self) -> None:
        for value in ("abc", "[abc]", "5", "[{run: a, paths: }]"):
            with self.subTest(value=value):
                project = self.project(config=BASE + f"slow_checks: {value}\n")
                code, out = self.guard_after(project, CONFIG, FULL.replace("docs_check: echo docs\n", ""))
                self.assertEqual(code, 0, out)

    def test_guard_r3_an_edit_that_is_not_committed_fails(self) -> None:
        project = self.project()
        project.write(CONFIG, FULL.replace(CHECK, "check: 'true'\n"))
        code, out = project.stone("check-oracles", "--base", "origin/dev")
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
