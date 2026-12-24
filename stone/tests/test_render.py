"""Tests for `stone render`: it writes the Cornerstone files, and it never loses a change of a person."""

from __future__ import annotations

import hashlib
import json
import os
import re
import unittest
from pathlib import Path

import yaml

from helpers import BASE, CONFIG, Repo

REPO = Path(__file__).resolve().parents[2]
MANIFEST = ".cornerstone/manifest.yaml"
WORKFLOW = ".github/workflows/cornerstone-checks.yml"
REVIEWER = ".claude/agents/reviewer.md"
SKILL = ".claude/skills/deliver/SKILL.md"
OLD_HOOK = 'python3 "$CLAUDE_PROJECT_DIR/.cornerstone/hooks/protect-paths.py"'


def files_of(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file() and ".git" not in path.parts}


class FilesTest(Repo):
    def render(self, extra: str = "", *args: str) -> str:
        self.write(CONFIG, BASE + extra)
        code, out = self.stone("render", *args)
        self.assertEqual(code, 0, out)
        return out

    def test_the_default_files(self) -> None:
        before = files_of(self.root)
        self.render()
        self.assertEqual(files_of(self.root) - before, {
            REVIEWER, ".claude/agents/tester.md", ".claude/skills/shape/SKILL.md", SKILL, ".claude/skills/test-strategy/SKILL.md",
            ".claude/skills/test-strategy/references/principles.md", ".cornerstone/hooks/pre-push", MANIFEST, WORKFLOW})
        self.assertTrue(os.access(self.root / ".cornerstone/hooks/pre-push", os.X_OK))

    def test_each_host_gets_each_role(self) -> None:
        self.render("hosts: [claude-code, opencode]\nroles: [reviewer, tester]\npaths: {tests: [e2e/, unit/]}\n")
        for folder in (".claude/agents", ".opencode/agents"):
            for role in ("reviewer", "tester"):
                text = self.read(f"{folder}/{role}.md")
                head = yaml.safe_load(text.split("---\n")[1])
                self.assertTrue(head["description"])
                self.assertIn("origin/dev", text)
                self.assertNotRegex(text, r"\$\w")
            self.assertIn("`e2e/`, `unit/`", self.read(f"{folder}/tester.md"))
        writes = [rule["action"] for rule in yaml.safe_load(self.read(".opencode/agents/reviewer.md").split("---\n")[1])
                  ["permissions"] if rule["effect"] == "allow"]
        self.assertNotIn("edit", writes)

    def test_the_tester_role_is_there_when_the_config_names_the_reviewer_only(self) -> None:
        self.render("roles: [reviewer]\n")
        self.assertTrue((self.root / ".claude/agents/tester.md").is_file())

    def test_no_role_names_a_model_version(self) -> None:
        self.render("hosts: [claude-code, opencode]\nroles: [reviewer, tester]\n")
        for path in files_of(self.root):
            if "/agents/" in path:
                self.assertNotRegex(self.read(path), r"(?i)(opus|sonnet|haiku|gpt)[- ]?\d")

    def test_a_second_render_changes_nothing(self) -> None:
        self.render()
        self.assertIn("0 written, 0 removed", self.render())
        self.assertEqual(self.stone("render", "--check")[0], 0)

    def test_check_writes_nothing(self) -> None:
        before = files_of(self.root)
        self.assertEqual(self.stone("render", "--check")[0], 1)
        self.assertEqual(files_of(self.root), before)

    def test_ci_none_removes_the_workflow(self) -> None:
        self.render()
        self.render("ci: none\n")
        self.assertFalse((self.root / ".github").exists())

    def test_a_file_that_a_person_changed_stays(self) -> None:
        self.render()
        for path in (REVIEWER, WORKFLOW):
            self.write(path, self.read(path) + "# mine\n")
        self.write(CONFIG, BASE.replace("dev", "main") + "ci: none\n")
        code, out = self.stone("render")
        self.assertEqual(code, 2, out)
        self.assertIn(f"--force replaces it: {REVIEWER}", out)
        self.assertIn(f"--force deletes it: {WORKFLOW}", out)
        self.assertIn("# mine", self.read(REVIEWER))
        self.assertIn("# mine", self.read(WORKFLOW))
        self.assertEqual(self.stone("render")[0], 2)  # the second run does not forget it
        self.assertEqual(self.stone("render", "--force")[0], 0)
        self.assertNotIn("# mine", self.read(REVIEWER))
        self.assertFalse((self.root / WORKFLOW).exists())

    def test_a_file_that_was_there_before_stays(self) -> None:
        self.write(REVIEWER, "my reviewer\n")
        self.assertEqual(self.stone("render")[0], 2)
        self.assertEqual(self.read(REVIEWER), "my reviewer\n")


class WorkflowTest(Repo):
    def workflow(self, extra: str = "") -> dict:
        self.write(CONFIG, BASE + extra)
        self.stone("render")
        return yaml.safe_load(self.read(WORKFLOW))

    def test_it_runs_only_for_a_ready_pr_and_stops_an_older_run(self) -> None:
        flow = self.workflow()
        self.assertEqual(flow[True], {"pull_request": {"types": ["opened", "reopened", "synchronize", "ready_for_review"]}})
        self.assertTrue(flow["concurrency"]["cancel-in-progress"])
        self.assertEqual(flow["permissions"], {"contents": "read"})
        self.assertEqual(list(flow["jobs"]), ["checks"])
        self.assertEqual(flow["jobs"]["checks"]["if"], "github.event.pull_request.draft == false")
        self.assertEqual(flow["jobs"]["checks"]["runs-on"], "ubuntu-latest")

    def test_the_last_step_is_stone_verify_against_the_base_of_the_pr(self) -> None:
        step = self.workflow()["jobs"]["checks"]["steps"][-1]
        self.assertEqual(step["run"].strip(), '"${RUNNER_TEMP}/stone/bin/stone" verify --ci --base "origin/${BASE_REF}"')
        self.assertEqual(step["env"], {"BASE_REF": "${{ github.base_ref }}"})

    def test_the_ci_keys_reach_the_job(self) -> None:
        sha = "b" * 40
        flow = self.workflow(f"""framework_commit: "{sha}"
ci:
  runs_on: [self-hosted, linux]
  env: {{WORKERS: 3}}
  secrets: [API_KEY]
  steps:
    - name: "Node: set up"
      uses: actions/setup-node@{sha}
      with: {{node-version: 24, cache: npm}}
    - run: |
        echo one
        echo "two" # three
""")
        job = flow["jobs"]["checks"]
        self.assertEqual(job["runs-on"], ["self-hosted", "linux"])
        self.assertEqual(job["steps"][1], {"name": "Node: set up", "uses": f"actions/setup-node@{sha}",
                                           "with": {"node-version": 24, "cache": "npm"}})
        self.assertEqual(job["steps"][2], {"run": 'echo one\necho "two" # three\n'})
        # The steps set up the runner, so stone is installed after them: a runner can have no Python venv.
        self.assertEqual(job["steps"][3]["env"]["STONE_REF"], sha)
        self.assertEqual(job["steps"][4]["env"], {"BASE_REF": "${{ github.base_ref }}", "WORKERS": "3",
                                                  "API_KEY": "${{ secrets.API_KEY }}"})

    def test_each_action_has_a_commit(self) -> None:
        self.workflow()
        for ref in re.findall(r"uses: \S+@(\S+)", self.read(WORKFLOW)):
            self.assertRegex(ref, r"^[0-9a-f]{40}$")


class MoveFromVersion1Test(Repo):
    """The first render of 2.x removes what 1.x wrote, and nothing else."""

    def old(self, entry_id: str, files: dict[str, str], **more: object) -> None:
        digest = hashlib.sha256()
        for path in sorted(files):
            digest.update(f"{path}\0{files[path]}\0".encode())
            self.write(path, files[path])
        self.entries.append({"id": entry_id, "source": "framework", "files": sorted(files), "hash": digest.hexdigest(), **more})

    def setUp(self) -> None:
        super().setUp()
        self.entries: list[dict] = []

    def move(self) -> tuple[int, str]:
        self.write(MANIFEST, yaml.safe_dump({"framework_version": "1.14.0", "components": self.entries}))
        return self.stone("render")

    def test_it_replaces_and_removes_the_files_that_nobody_changed(self) -> None:
        self.old("role.reviewer", {REVIEWER: "old\n"})
        self.old("hook.path-match", {".cornerstone/lib/path_match.py": "x\n"})
        self.old("trigger.label.a", {".github/workflows/cornerstone-a-label.yml": "a\n"})
        self.write(".github/workflows/ci.yml", "mine\n")
        code, out = self.move()
        self.assertEqual(code, 0, out)
        self.assertIn("You are the reviewer", self.read(REVIEWER))
        self.assertFalse((self.root / ".cornerstone/lib").exists())
        self.assertFalse((self.root / ".github/workflows/cornerstone-a-label.yml").exists())
        self.assertEqual(self.read(".github/workflows/ci.yml"), "mine\n")
        self.assertEqual(self.stone("render", "--check")[0], 0)

    def test_it_keeps_a_changed_file_and_a_component_of_the_repo(self) -> None:
        self.old("role.planner", {".claude/agents/planner.md": "old\n"})
        self.write(".claude/agents/planner.md", "changed\n")
        self.old("skill.mine", {".claude/skills/mine/SKILL.md": "mine\n"}, source="repo")
        code, out = self.move()
        self.assertEqual(code, 2, out)
        self.assertIn("--force deletes it: .claude/agents/planner.md", out)
        self.assertEqual(self.read(".claude/agents/planner.md"), "changed\n")
        self.assertEqual(self.read(".claude/skills/mine/SKILL.md"), "mine\n")
        self.assertEqual(self.stone("render")[0], 2)

    def test_a_pack_loses_only_the_skills_that_nobody_changed(self) -> None:
        paths = {name: f".claude/skills/{name}/SKILL.md" for name in ("one", "two")}
        hashes = {name: hashlib.sha256(f"{path}\0{name}\n\0".encode()).hexdigest() for name, path in paths.items()}
        for name, path in paths.items():
            self.write(path, f"{name}\n")
        self.entries.append({"id": "pack.p", "source": "framework", "files": sorted(paths.values()), "skills": hashes})
        self.write(paths["two"], "changed\n")
        self.write(".claude/skills/one/notes.md", "mine\n")
        self.assertEqual(self.move()[0], 2)
        self.assertFalse((self.root / paths["one"]).exists())
        self.assertEqual(self.read(paths["two"]), "changed\n")
        self.assertEqual(self.read(".claude/skills/one/notes.md"), "mine\n")

    def settings(self, extra: dict) -> tuple[int, str]:
        hook = {"matcher": "Edit", "hooks": [{"type": "command", "command": OLD_HOOK}]}
        data = {"hooks": {"PreToolUse": [hook, *extra.get("hooks", [])]}, "permissions": {"allow": ["Bash(old *)", *extra.get("allow", [])]}}
        digest = hashlib.sha256(json.dumps("Bash(old *)").encode()).hexdigest()[:16]
        self.write(".claude/settings.json", json.dumps({**data, **extra.get("top", {})}))
        self.entries.append({"id": "hook.settings", "source": "framework", "files": [".claude/settings.json"],
                             "hash": "x", "owned": [f"/permissions/allow={digest}"]})
        return self.move()

    def test_settings_that_only_1x_wrote_go(self) -> None:
        code, out = self.settings({})
        self.assertEqual(code, 0, out)
        self.assertFalse((self.root / ".claude/settings.json").exists())

    def test_the_settings_of_a_person_stay(self) -> None:
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "mine.sh"}]}
        self.settings({"hooks": [mine], "allow": ["Bash(mine *)"], "top": {"env": {}, "model": "é"}})
        self.assertEqual(json.loads(self.read(".claude/settings.json")), {
            "hooks": {"PreToolUse": [mine]}, "permissions": {"allow": ["Bash(mine *)"]}, "env": {}, "model": "é"})

    def test_settings_that_are_not_json_stay_and_give_a_note(self) -> None:
        self.entries.append({"id": "hook.settings", "source": "framework", "files": [".claude/settings.json"], "hash": "x"})
        self.write(".claude/settings.json", "// mine\n{}\n")
        code, out = self.move()
        self.assertEqual(code, 0, out)
        self.assertIn("by hand", out)
        self.assertEqual(self.read(".claude/settings.json"), "// mine\n{}\n")


class CheckTest(Repo):
    def test_it_fails_for_a_dead_link_and_for_an_old_file(self) -> None:
        self.stone("render")
        self.write("README.md", "[a](src/a.txt) [b](/src/a.txt#x) [c](https://example.com)\n```\n[d](no.md)\n```\n")
        self.assertEqual(self.stone("check")[0], 0)
        self.write("docs/a.md", "[e](../src/none.txt)\n")
        code, out = self.stone("check")
        self.assertEqual(code, 1)
        self.assertIn("docs/a.md:1", out)
        (self.root / "docs/a.md").unlink()
        self.write(SKILL, "old\n")
        self.assertEqual(self.stone("check")[0], 1)

    def test_a_dead_link_in_a_file_that_paths_links_names_fails(self) -> None:
        self.write(CONFIG, BASE + "paths: {links: [README.md]}\n")
        self.stone("render")
        self.assertEqual(self.stone("check")[0], 0)
        self.write("README.md", "[a](src/none.txt)\n")
        code, out = self.stone("check")
        self.assertEqual(code, 1)
        self.assertIn("README.md:1", out)


class SkillCopyTest(unittest.TestCase):
    def test_the_package_has_the_skills_of_the_plugin(self) -> None:
        copies = REPO / "stone/src/stone/templates/skills"
        for skill in ("deliver", "shape", "test-strategy"):
            for path in (REPO / "plugins/cornerstone/skills" / skill).rglob("*"):
                if path.is_file():
                    copy = copies / path.relative_to(REPO / "plugins/cornerstone/skills")
                    self.assertEqual(copy.read_bytes(), path.read_bytes(), copy)


if __name__ == "__main__":
    unittest.main()
