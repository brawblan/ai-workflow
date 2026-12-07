"""Tests for the default-on skill packs that `stone render` writes (D129)."""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import framework_check, packs, render

TESTS = Path(__file__).resolve().parent
REAL_FRAMEWORK = TESTS.parents[1] / "framework"
TODAY = dt.date(2026, 12, 7)
BASE = """framework_version: 1.8.0
harness: claude-code
model_profile: claude-5
profiles: [single-ticket]
branches: {integration: dev, main: main}
commands:
  install: pip install .
  test_unit: python -m unittest
  all_checks: make check
paths:
  tests: [tests/]
  checks: [.github/workflows/, .cornerstone/checks/]
  plans: docs/plans/
owners: {default: octocat}
"""
PACKS_CONFIG = """order: [local, alpha, beta]
disabled:
  - beta/skills/hidden
"""
SKILLS = {
    "local/skills/mine/SKILL.md": "---\nname: mine\n---\nlocal text\n",
    "alpha/skills/one/SKILL.md": "---\nname: one\n---\nalpha one\n",
    "alpha/skills/one/references/ref.md": "reference\n",
    "alpha/skills/two/SKILL.md": "---\nname: two\n---\nalpha two\n",
    "alpha/skills/two/scripts/run.sh": "#!/usr/bin/env bash\necho hi\n",
    "beta/skills/two/SKILL.md": "---\nname: two\n---\nbeta two, shadowed\n",
    "beta/skills/three/SKILL.md": "---\nname: three\n---\nbeta three\n",
    "beta/skills/hidden/SKILL.md": "---\nname: hidden\n---\noff in packs/config.yaml\n",
}
DIR = ".claude/skills/"


class PacksBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tmp_path = Path(tmp.name)
        self.top = tmp_path / "fw"
        self.top.mkdir()
        (self.top / "framework").symlink_to(REAL_FRAMEWORK)
        self.framework = self.top / "framework"
        (self.top / "packs").mkdir()
        (self.top / "packs" / "config.yaml").write_text(PACKS_CONFIG, encoding="utf-8")
        for path, text in SKILLS.items():
            self.put(self.top / "packs" / path, text)
        self.root = tmp_path / "repo"
        (self.root / ".cornerstone").mkdir(parents=True)

    @staticmethod
    def put(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def config(self, **extra: object) -> None:
        data = yaml.safe_load(BASE) | extra
        (self.root / ".cornerstone" / "config.yaml").write_text(
            yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    def go(self) -> tuple[render.Result, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = render.render(self.root, self.framework, today=TODAY)
        return result, err.getvalue()

    def skills(self) -> list[str]:
        folder = self.root / DIR
        return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []

    def manifest(self) -> dict:
        return yaml.safe_load((self.root / ".cornerstone" / "manifest.yaml").read_text(encoding="utf-8"))

    def entry(self, component_id: str) -> dict:
        return next(item for item in self.manifest()["components"] if item["id"] == component_id)


class DefaultOnTest(PacksBase):
    def test_packs_are_on_without_a_key(self) -> None:
        self.config()
        result, _ = self.go()
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(self.skills(), ["mine", "one", "three", "two"])
        self.assertEqual((self.root / DIR / "two" / "SKILL.md").read_text(encoding="utf-8"),
                         SKILLS["alpha/skills/two/SKILL.md"])  # the first source wins
        self.assertTrue((self.root / DIR / "one" / "references" / "ref.md").is_file())

    def test_a_second_render_changes_nothing(self) -> None:
        self.config()
        self.go()
        result, _ = self.go()
        self.assertEqual((result.wrote, result.drift), ([], []))

    def test_manifest_has_one_component_for_each_pack_and_a_hash_for_each_skill(self) -> None:
        self.config()
        self.go()
        entry = self.entry("pack.alpha")
        self.assertEqual(entry["kind"], "pack")
        self.assertEqual(sorted(entry["skills"]), ["one", "two"])
        self.assertIn(f"{DIR}one/references/ref.md", entry["files"])
        self.assertEqual(sorted(self.entry("pack.local")["skills"]), ["mine"])

    def test_a_script_with_a_shebang_line_can_run(self) -> None:
        self.config()
        self.go()
        self.assertTrue((self.root / DIR / "two" / "scripts" / "run.sh").stat().st_mode & 0o100)

    def test_a_repo_before_1_8_0_gets_no_pack(self) -> None:
        self.config(framework_version="1.7.0")
        self.go()
        self.assertEqual(self.skills(), [])

    def test_the_packs_folder_is_optional(self) -> None:
        self.config()
        for path in sorted((self.top / "packs").rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        (self.top / "packs").rmdir()
        self.go()
        self.assertEqual(self.skills(), [])

    def test_an_adapter_with_no_skills_dir_gets_no_pack(self) -> None:
        self.config(harness="opencode", model_profile="claude-5")
        registry = yaml.safe_load((REAL_FRAMEWORK / "adapters" / "opencode" / "components.yaml")
                                  .read_text(encoding="utf-8"))
        self.assertNotIn("skills_dir", registry)


class OptOutTest(PacksBase):
    def test_none_turns_all_packs_off(self) -> None:
        self.config(packs="none")
        self.go()
        self.assertEqual(self.skills(), [])

    def test_disabled_turns_off_one_skill_and_one_pack(self) -> None:
        self.config(packs={"disabled": ["alpha/skills/one", "beta"]})
        self.go()
        self.assertEqual(self.skills(), ["mine", "two"])

    def test_disabling_a_skill_after_the_first_render_removes_its_files(self) -> None:
        self.config()
        self.go()
        self.config(packs={"disabled": ["alpha/skills/one"]})
        result, _ = self.go()
        self.assertEqual(self.skills(), ["mine", "three", "two"])
        self.assertIn(f"{DIR}one/SKILL.md", result.removed)
        self.assertNotIn("one", self.entry("pack.alpha")["skills"])

    def test_turning_the_packs_back_on_writes_the_files_again(self) -> None:
        self.config(packs="none")
        self.go()
        self.config()
        self.go()
        self.assertEqual(self.skills(), ["mine", "one", "three", "two"])

    def test_none_after_the_first_render_removes_each_file_that_render_wrote(self) -> None:
        self.config()
        self.go()
        self.config(packs="none")
        self.go()
        self.assertEqual(self.skills(), [])
        self.assertEqual([item["id"] for item in self.manifest()["components"]
                          if item["id"].startswith("pack.")], [])

    def test_a_skill_that_a_person_changed_stays_when_it_is_turned_off(self) -> None:
        self.config()
        self.go()
        (self.root / DIR / "one" / "SKILL.md").write_text("my edit\n", encoding="utf-8")
        self.config(packs={"disabled": ["alpha/skills/one"]})
        result, err = self.go()
        self.assertEqual(result.exit_code, 0)
        self.assertEqual((self.root / DIR / "one" / "SKILL.md").read_text(encoding="utf-8"), "my edit\n")
        self.assertIn("one", result.kept)
        self.assertIn("no longer owns", err)
        self.assertNotIn("one", self.entry("pack.alpha")["skills"])

    def test_none_keeps_a_skill_that_a_person_changed(self) -> None:
        self.config()
        self.go()
        (self.root / DIR / "three" / "SKILL.md").write_text("mine now\n", encoding="utf-8")
        self.config(packs="none")
        self.go()
        self.assertEqual(self.skills(), ["three"])


class ReplaceTest(PacksBase):
    def test_a_skill_of_the_repo_replaces_the_pack_skill_of_that_name(self) -> None:
        self.put(self.root / DIR / "one" / "SKILL.md", "---\nname: one\n---\nrepo text\n")
        self.config()
        result, err = self.go()
        self.assertEqual(result.exit_code, 0)
        self.assertEqual((self.root / DIR / "one" / "SKILL.md").read_text(encoding="utf-8"),
                         "---\nname: one\n---\nrepo text\n")
        self.assertFalse((self.root / DIR / "one" / "references").exists())
        self.assertIn("is a skill of this repo", err)
        self.assertNotIn("one", self.entry("pack.alpha")["skills"])

    def test_the_replacement_stays_on_later_renders(self) -> None:
        self.put(self.root / DIR / "one" / "SKILL.md", "repo text\n")
        self.config()
        self.go()
        result, _ = self.go()
        self.assertEqual((result.wrote, result.drift, result.removed), ([], [], []))
        self.assertEqual((self.root / DIR / "one" / "SKILL.md").read_text(encoding="utf-8"), "repo text\n")

    def test_a_pack_skill_that_a_person_changed_is_drift(self) -> None:
        self.config()
        self.go()
        (self.root / DIR / "two" / "SKILL.md").write_text("edited\n", encoding="utf-8")
        result, _ = self.go()
        self.assertEqual(result.exit_code, 2)
        self.assertEqual(result.drift, [f"{DIR}two/"])
        self.assertEqual((self.root / DIR / "two" / "SKILL.md").read_text(encoding="utf-8"), "edited\n")

    def test_drift_of_one_skill_does_not_stop_the_other_skills(self) -> None:
        self.config()
        self.go()
        (self.root / DIR / "two" / "SKILL.md").write_text("edited\n", encoding="utf-8")
        self.put(self.top / "packs" / "alpha/skills/one/SKILL.md", "---\nname: one\n---\nnew text\n")
        self.go()
        self.assertIn("new text", (self.root / DIR / "one" / "SKILL.md").read_text(encoding="utf-8"))


class UpdateTest(PacksBase):
    def test_an_upstream_change_updates_a_skill_that_nobody_changed(self) -> None:
        self.config()
        self.go()
        self.put(self.top / "packs" / "alpha/skills/one/SKILL.md", "---\nname: one\n---\nnew text\n")
        result, _ = self.go()
        self.assertEqual(result.exit_code, 0)
        self.assertIn("new text", (self.root / DIR / "one" / "SKILL.md").read_text(encoding="utf-8"))

    def test_a_file_that_the_pack_dropped_is_removed(self) -> None:
        self.config()
        self.go()
        (self.top / "packs" / "alpha/skills/one/references/ref.md").unlink()
        result, _ = self.go()
        self.assertIn(f"{DIR}one/references/ref.md", result.removed)
        self.assertFalse((self.root / DIR / "one" / "references").exists())

    def test_a_new_skill_in_a_pack_is_added(self) -> None:
        self.config()
        self.go()
        self.put(self.top / "packs" / "alpha/skills/four/SKILL.md", "---\nname: four\n---\nnew skill\n")
        self.go()
        self.assertIn("four", self.skills())

    def test_a_dry_run_writes_and_removes_nothing(self) -> None:
        self.config()
        with contextlib.redirect_stderr(io.StringIO()):
            render.render(self.root, self.framework, dry_run=True, today=TODAY)
        self.assertEqual(self.skills(), [])


class ConfigProblemsTest(unittest.TestCase):
    def test_valid_values(self) -> None:
        for value in ("none", "default", {"disabled": ["a/skills/b"]}, {"disabled": []}, {}):
            self.assertEqual(packs.problems({"packs": value}), [], value)
        self.assertEqual(packs.problems({}), [])

    def test_a_value_that_is_not_valid(self) -> None:
        for value in ("off", True, ["a"], {"enabled": ["a"]}, {"disabled": "a"},
                      {"disabled": ["/abs"]}, {"disabled": ["../x"]}, {"disabled": [""]}):
            self.assertEqual(len(packs.problems({"packs": value})), 1, value)

    def test_stone_check_reports_the_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".cornerstone").mkdir()
            (root / ".cornerstone" / "config.yaml").write_text(BASE + "packs: off\n", encoding="utf-8")
            messages = [finding.message for finding in framework_check.check_config(root, REAL_FRAMEWORK)]
        self.assertTrue(any("packs value is not valid" in message for message in messages), messages)


class RealPacksTest(unittest.TestCase):
    """The packs folder of this repo."""

    def test_the_resolver_script_and_render_pick_the_same_skills(self) -> None:
        import importlib.util
        import subprocess
        import sys
        script = REAL_FRAMEWORK.parent / "packs" / "resolve.py"
        out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
                             check=True).stdout
        listed = {line.split()[0] for line in out.split("Shadowed")[0].splitlines()[1:] if line.strip()}
        skills = packs.active_skills(REAL_FRAMEWORK.parent / "packs", {})
        self.assertEqual({skill.name for skill in skills}, listed)
        self.assertEqual(len(skills), len({skill.name for skill in skills}))
        self.assertIsNotNone(importlib.util.find_spec("stone.packs"))

    def test_no_two_default_skills_write_the_same_path(self) -> None:
        skills = packs.active_skills(REAL_FRAMEWORK.parent / "packs", {})
        paths = [path for skill in skills for path in packs.target_paths(".claude/skills/", skill)]
        self.assertEqual(len(paths), len(set(paths)))


if __name__ == "__main__":
    unittest.main()
