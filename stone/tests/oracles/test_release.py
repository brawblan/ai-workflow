"""Oracle for the release file: release.R1 of docs/testing-strategy.md."""

from __future__ import annotations

import os
import re
import shutil
import sys
import unittest
from pathlib import Path

from . import BASE, REPO, STONE, Project, environment, run, temp_folder

STRATEGY = """---
approved: 2026-12-01
---
## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| export.R1 | An export has each row. | unit |
"""


class ReleaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.pyz = temp_folder(self) / "stone.pyz"
        code, out = run([sys.executable, str(REPO / "stone/build_zipapp.py"), "--out", str(self.pyz)], REPO)
        self.assertEqual(code, 0, out)
        self.alone = environment()
        del self.alone["PYTHONPATH"]

    def installed_stone(self) -> list[str]:
        """Install the package as a user does: a copy in a new venv, and not the source folder."""
        folder = temp_folder(self)
        shutil.copytree(REPO / "stone", folder / "source",
                        ignore=shutil.ignore_patterns("build", "*.egg-info", "__pycache__", "tests"))
        for command in ([sys.executable, "-m", "venv", str(folder / "venv")],
                        [str(folder / "venv/bin/pip"), "install", "--quiet", str(folder / "source")]):
            code, out = run(command, folder, self.alone)
            self.assertEqual(code, 0, out)
        return [str(folder / "venv/bin/stone")]

    def project(self) -> Project:
        return Project(self, config=BASE + "paths: {tests: [tests/]}\n",
                       files={"tests/oracles/a.py": "expect 1\n", "docs/testing-strategy.md": STRATEGY,
                              "README.md": "[a](docs/none.md)\n"})

    def results(self, command: list[str], env: dict[str, str]) -> list[tuple[int, str]]:
        """Run the same steps in a new project. Return the exit code and the output of each."""
        project = self.project()
        found = []

        def step(*args: str) -> None:
            code, out = run([*command, *args], project.root, env)
            out = out.replace(str(project.root), "ROOT")
            out = re.sub(r"\(\d+s\)|log: \S+", "", out)
            found.append((code, " ".join([*args, "->", out])))

        for args in (["--version"], ["render"], ["render", "--check"], ["check"], ["check-tests"], ["hook", "install"]):
            step(*args)
        project.commit("chore: render")
        step("verify")
        project.write("tests/oracles/a.py", "expect 2\n")
        project.commit("test: weaker")
        step("check-oracles", "--base", "origin/dev")
        step("verify")
        step("verify", "--base", "origin/nope")
        files = sorted(path for path in (project.root / ".claude").rglob("*") if path.is_file())
        found.append((0, "".join(path.read_text(encoding="utf-8") for path in files)))
        return found

    def test_release_r1_the_zipapp_and_the_installed_stone_give_the_same_results(self) -> None:
        installed = self.results(self.installed_stone(), self.alone)
        # -I and -S: no installed package and no PYTHONPATH, so the file must hold all that it needs.
        released = self.results([sys.executable, "-I", "-S", str(self.pyz)], self.alone)
        self.assertEqual(released, installed)
        self.assertEqual({code for code, _ in installed}, {0, 1, 2})

    def test_release_r1_the_file_runs_by_itself(self) -> None:
        env = {**self.alone, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{self.alone['PATH']}"}
        code, out = run([str(self.pyz), "--version"], self.pyz.parent, env)
        self.assertEqual((code, out), run([*STONE, "--version"], self.pyz.parent))


if __name__ == "__main__":
    unittest.main()
