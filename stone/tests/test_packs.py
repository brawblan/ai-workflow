"""Tests for the removal of the skills that an older render copied from the packs (D164)."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import packs, render

FRAMEWORK = Path(__file__).resolve().parents[2] / "framework"
MANIFEST = ".cornerstone/manifest.yaml"
CONFIG = """framework_version: 1.14.0
harness: claude-code
model_profile: claude-5
profiles: [single-ticket]
branches: {integration: dev, main: main}
commands: {install: pip install ., test_unit: python -m unittest, all_checks: make check}
paths: {tests: [tests/], checks: [.github/workflows/, .cornerstone/checks/], plans: docs/plans/}
owners: {default: octocat}
packs: {disabled: [old-pack]}
"""
ONE = {".claude/skills/one/SKILL.md": "---\nname: one\n---\r\ntext\r\n", ".claude/skills/one/refs/a.md": "a\n"}
TWO = {".claude/skills/two/SKILL.md": "two\n"}


class RetirePacksTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write(".cornerstone/config.yaml", CONFIG)
        for path, text in (ONE | TWO | {".claude/skills/own/SKILL.md": "mine\n"}).items():
            self.write(path, text)
        entry = {"id": "pack.alpha", "source": "framework", "files": sorted(ONE | TWO),
                 "skills": {"one": packs.skill_hash(ONE), "two": packs.skill_hash(TWO)}}
        self.write(MANIFEST, yaml.safe_dump({"framework_version": "1.14.0", "components": [entry]}))

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def render(self, **options: bool) -> str:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            render.render(self.root, FRAMEWORK, **options)
        return err.getvalue()

    def skills(self) -> list[str]:
        return sorted(path.parent.name for path in (self.root / ".claude/skills").rglob("SKILL.md"))

    def pack_ids(self) -> list[str]:
        manifest = yaml.safe_load((self.root / MANIFEST).read_text(encoding="utf-8"))
        return [entry["id"] for entry in manifest["components"] if entry["id"].startswith("pack.")]

    def test_the_copied_skills_go_and_the_own_skill_stays(self) -> None:
        self.render()
        self.assertEqual(self.skills(), ["own"])
        self.assertFalse((self.root / ".claude/skills/one").exists())
        self.assertEqual(self.pack_ids(), [])

    def test_a_skill_that_a_person_changed_stays_with_a_note(self) -> None:
        self.write(".claude/skills/one/refs/a.md", "changed\n")
        self.assertIn("the pack skill one has changes of a person", self.render())
        self.assertEqual(self.skills(), ["one", "own"])
        self.assertEqual(self.pack_ids(), [])

    def test_a_skill_with_a_file_that_a_person_deleted_stays(self) -> None:
        (self.root / ".claude/skills/one/refs/a.md").unlink()
        self.render()
        self.assertEqual(self.skills(), ["one", "own"])

    def test_a_dry_run_removes_nothing(self) -> None:
        self.render(dry_run=True)
        self.assertEqual(self.skills(), ["one", "own", "two"])


if __name__ == "__main__":
    unittest.main()
