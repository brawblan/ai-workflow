"""Oracle for the OpenCode offload: offload.R1 of docs/testing-strategy.md."""

from __future__ import annotations

import unittest

from . import REPO, Project, run, temp_folder

SCRIPT = str(REPO / "plugins/cornerstone/skills/opencode-offload/scripts/offload.sh")
PROTECTED = (".claude/settings.json", ".claude/skills/é/SKILL.md", ".cornerstone/config.yaml",
             ".github/workflows/ci.yml", ".opencode/agents/a b.md", "opencode.json", "AGENTS.md", "CLAUDE.md")
TEXT = "".join(f"line {number}\n" for number in range(20))


class OffloadTest(unittest.TestCase):
    def patch_of(self, project: Project, change: str, path: str) -> str:
        """Make the change, save it as a patch, and put the repo back."""
        target = project.root / path
        if change == "add":
            project.write(path + ".new.md", TEXT)
        elif change == "edit":
            project.write(path, TEXT + "more\n")
        elif change == "delete":
            target.unlink()
        elif change == "move away":
            project.git("mv", path, "moved.txt")
        else:
            target.unlink()
            project.git("mv", "plain.txt", path)
        project.git("add", "-A")
        patch = temp_folder(self) / "change.patch"
        code, out = run(["git", "diff", "--cached", "-M", "--binary", f"--output={patch}"], project.root)
        self.assertEqual(code, 0, out)
        project.git("reset", "-q", "--hard")
        return str(patch)

    def test_offload_r1_no_patch_changes_a_protected_path(self) -> None:
        files = {path: TEXT for path in PROTECTED if path != "check.sh"}
        project = Project(self, files={**files, "plain.txt": "other\n" * 20})
        every = ("edit", "delete", "move away", "move onto")
        for path in PROTECTED:
            # A move is the hard case. A name with a letter outside ASCII is the other one.
            changes = (*every, "add") if "é" in path else every if path == "AGENTS.md" else ("edit", "move away")
            for change in changes:
                with self.subTest(path=path, change=change):
                    patch = self.patch_of(project, change, path)
                    code, out = run(["bash", SCRIPT, "--apply", patch], project.root)
                    self.assertEqual(code, 1, out)
                    self.assertIn("protected path", out)
                    self.assertEqual(project.git("status", "--porcelain"), "")
                    project.git("reset", "-q", "--hard")
                    project.git("clean", "-q", "-f", "-d")

    def test_offload_r1_another_case_of_a_protected_name_is_protected(self) -> None:
        for path in ("Agents.md", "claude.MD", ".Claude/settings.json", ".GitHub/workflows/x.yml"):
            with self.subTest(path=path):
                project = Project(self, files={"plain.txt": TEXT})
                project.write(path, TEXT)
                project.git("add", "-A")
                patch = temp_folder(self) / "change.patch"
                project.git("diff", "--cached", f"--output={patch}")
                project.git("reset", "-q", "--hard")
                code, out = run(["bash", SCRIPT, "--apply", str(patch)], project.root)
                self.assertEqual(code, 1, out)
                self.assertIn("protected path", out)

    def test_offload_r1_a_letter_that_a_mac_reads_as_ascii_is_protected(self) -> None:
        project = Project(self, files={"plain.txt": TEXT})
        for path in ("AGENT\u017f.md", "opencode.j\u017fon", ".corner\u017ftone/config.yaml", ".corner\ufb05one/a"):
            with self.subTest(path=ascii(path)):
                patch = temp_folder(self) / "change.patch"
                patch.write_text(f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
                                 "@@ -0,0 +1 @@\n+rules\n", encoding="utf-8")
                code, out = run(["bash", SCRIPT, "--apply", str(patch)], project.root)
                self.assertEqual(code, 1, out)
                self.assertIn("protected path", out)

    def test_offload_r1_a_patch_of_another_file_applies(self) -> None:
        project = Project(self, files={"plain.txt": TEXT})
        patch = self.patch_of(project, "edit", "plain.txt")
        code, out = run(["bash", SCRIPT, "--apply", patch], project.root)
        self.assertEqual(code, 0, out)
        self.assertIn("more", project.read("plain.txt"))


if __name__ == "__main__":
    unittest.main()
