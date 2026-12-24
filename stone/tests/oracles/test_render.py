"""Oracle for `stone render`: render.R1 of docs/testing-strategy.md."""

from __future__ import annotations

import unittest

from . import BASE, CONFIG, Project

WIDE = "hosts: [claude-code, opencode]\nroles: [reviewer, tester]\n"
MINE = "\n# my own line\n"


class RenderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.project = Project(self, config=BASE + WIDE)
        before = self.files()
        self.assertEqual(self.project.stone("render")[0], 0)
        self.written = sorted(self.files() - before - {".cornerstone/manifest.yaml"})
        self.assertGreater(len(self.written), 8, self.written)

    def files(self) -> set[str]:
        root = self.project.root
        return {path.relative_to(root).as_posix() for path in root.rglob("*")
                if path.is_file() and ".git" not in path.relative_to(root).parts}

    def change_each_file(self) -> dict[str, str]:
        for path in self.written:
            self.project.write(path, self.project.read(path) + MINE)
        return {path: self.project.read(path) for path in self.written}

    def test_render_r1_a_changed_file_is_not_replaced(self) -> None:
        mine = self.change_each_file()
        for attempt in (1, 2):
            with self.subTest(attempt=attempt):
                code, out = self.project.stone("render")
                self.assertEqual(code, 2, out)
                self.assertEqual({path: self.project.read(path) for path in self.written}, mine)

    def test_render_r1_a_changed_file_is_not_deleted(self) -> None:
        mine = self.change_each_file()
        self.project.write(CONFIG, BASE + "ci: none\n")  # this drops the workflow, one host, and one role
        code, out = self.project.stone("render")
        self.assertEqual(code, 2, out)
        self.assertEqual({path: self.project.read(path) for path in self.written}, mine)

    def test_render_r1_a_file_that_was_there_before_is_not_replaced(self) -> None:
        project = Project(self, config=BASE + WIDE, files={path: MINE for path in self.written})
        code, out = project.stone("render")
        self.assertEqual(code, 2, out)
        self.assertEqual({path: project.read(path) for path in self.written}, {path: MINE for path in self.written})

    def test_render_r1_force_replaces_the_changes(self) -> None:
        self.change_each_file()
        code, out = self.project.stone("render", "--force")
        self.assertEqual(code, 0, out)
        for path in self.written:
            self.assertNotIn(MINE, self.project.read(path), path)

    def test_render_r1_a_second_render_changes_nothing(self) -> None:
        first = {path: self.project.read(path) for path in self.files()}
        self.assertEqual(self.project.stone("render")[0], 0)
        self.assertEqual({path: self.project.read(path) for path in self.files()}, first)


if __name__ == "__main__":
    unittest.main()
