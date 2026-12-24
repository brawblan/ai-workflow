"""Oracles for the oracle guard: guard.R1 and guard.R2 of docs/testing-strategy.md."""

from __future__ import annotations

import unittest

from .support import BASE, CONFIG, Project

# More than a few, in a folder, in another language, and with a space in the name.
ORACLES = ("tests/oracles/a.py", "tests/oracles/b.py", "tests/oracles/c.py", "tests/oracles/d.py",
           "tests/oracles/deep/e.spec.ts", "tests/oracles/my f.py")


def yes(path: str) -> str:
    return f'Oracle-change: {path} The owner said "drop it".'


class GuardTest(unittest.TestCase):
    def project(self) -> Project:
        return Project(self, files={path: f"expect {path}\n" for path in ORACLES})

    def guard(self, project: Project) -> tuple[int, str]:
        return project.stone("check-oracles", "--base", "origin/dev")

    def branch(self, project: Project) -> None:
        project.git("checkout", "-q", "-f", "-B", "work", "origin/dev")
        project.git("clean", "-q", "-f", "-d")

    def test_guard_r1_each_way_to_change_an_oracle_needs_a_yes_for_its_path(self) -> None:
        project = self.project()
        path = ORACLES[0]
        changes = {
            "edit": lambda: project.write(path, "weaker\n"),
            "empty": lambda: project.write(path, ""),
            "delete": lambda: (project.root / path).unlink(),
            "move out": lambda: project.git("mv", path, "old.py"),
            "move inside": lambda: project.git("mv", path, "tests/oracles/_a.py"),
        }
        cases = [(change, name, trailer, expected) for change in changes
                 for name, trailer, expected in (("no trailer", "", 1), ("the path", yes(path), 0))]
        cases += [("edit", "no words", f"Oracle-change: {path}", 1), ("edit", "another path", yes(ORACLES[1]), 1),
                  ("edit", "another case", yes(path.upper()), 1)]
        for change, name, trailer, expected in cases:
            with self.subTest(change=change, trailer=name):
                self.branch(project)
                changes[change]()
                project.commit(f"test: change\n\n{trailer}")
                code, out = self.guard(project)
                self.assertEqual(code, expected, out)
                self.assertIn(path, out)

    def test_guard_r1_one_yes_does_not_cover_the_other_changed_oracles(self) -> None:
        project = self.project()
        for missing in ORACLES:
            with self.subTest(missing=missing):
                self.branch(project)
                for path in ORACLES:
                    project.write(path, "weaker\n")
                project.commit("test: change\n\n" + "\n".join(yes(path) for path in ORACLES if path != missing))
                code, out = self.guard(project)
                self.assertEqual(code, 1, out)
                self.assertEqual([line for line in out.splitlines() if "FAIL" in line and missing in line],
                                 [line for line in out.splitlines() if "FAIL" in line], out)

    def test_guard_r1_a_branch_cannot_stop_guarding_a_folder(self) -> None:
        for value in ("none", "[other/]"):
            with self.subTest(value=value):
                project = self.project()
                self.branch(project)
                project.write(CONFIG, f"{BASE}oracles: {value}\n")
                project.commit("chore: config")
                self.assertEqual(self.guard(project)[0], 1)
                project.write(ORACLES[0], "weaker\n")
                project.commit(f"test: change\n\n{yes('tests/oracles/')}")
                code, out = self.guard(project)
                self.assertEqual(code, 1, out)
                self.assertIn(ORACLES[0], out)

    def test_guard_r1_an_edit_that_is_not_committed_fails(self) -> None:
        project = self.project()
        self.branch(project)
        project.write(ORACLES[0], "weaker\n")
        self.assertEqual(self.guard(project)[0], 1)

    def test_guard_r1_a_new_oracle_and_other_files_pass(self) -> None:
        project = self.project()
        self.branch(project)
        project.write("tests/oracles/new.py", "expect new\n")
        project.write("src/code.py", "x = 1\n")
        project.commit("test: new oracle")
        code, out = self.guard(project)
        self.assertEqual(code, 0, out)

    def test_guard_r2_a_guard_that_cannot_compare_fails(self) -> None:
        project = self.project()
        code, out = project.stone("check-oracles", "--base", "origin/nope")
        self.assertEqual(code, 1, out)
        project.git("checkout", "-q", "--orphan", "alone")
        project.commit("no history in common")
        code, out = self.guard(project)
        self.assertEqual(code, 1, out)

    def test_guard_r2_a_config_that_the_guard_cannot_read_fails(self) -> None:
        for text in ("oracles: 5\n", "oracles: [\n"):
            with self.subTest(text=text):
                project = Project(self, config=BASE + text, files={ORACLES[0]: "expect\n"})
                code, out = self.guard(project)
                self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
