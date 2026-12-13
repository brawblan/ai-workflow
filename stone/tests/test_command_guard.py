"""Tests for the command guard (D145): the key, the rendered hook, and the hook decisions.

The hook is rendered, written to a temporary folder, and run as a process on each command.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from golden_helpers import render_config
from stone import command_guard

CONFIG = """framework_version: 1.12.0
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
HOOK = ".cornerstone/hooks/command-guard.py"
SETTINGS = ".claude/settings.json"
GIT_ID = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
ACTIVE_HOOK = Path()  # the hook that decide runs; a test class sets it
TABLE = (
    ("git add -A", "deny"),
    ("git add --all", "deny"),
    ("git add -Av", "deny"),
    ("git status && git add -A", "deny"),
    ("FOO=1 git add -A", "deny"),
    ("git add a.py", ""),
    ("echo 'git add -A'", ""),
    ("git push origin dev", "ask"),
    ("git push origin HEAD:main", "ask"),
    ("git -C . push origin dev", "ask"),
    ("git push origin --delete dev", "ask"),
    ("git push -u origin feature/x", ""),
    ("git push", ""),
    ("git push --force origin feature/x", "ask"),
    ("git push -f", "ask"),
    ("git push --force-with-lease", "ask"),
    ("git push origin +feature/x", "ask"),
    ("git commit --no-verify -m x", "ask"),
    ("git commit -n -m x", "ask"),
    ("git commit -m 'hello -n'", ""),
    ("gh pr merge 5 --auto --squash", "ask"),
    ("gh pr merge 5 --squash", ""),
    ("git push origin 'unterminated", ""),
)


def config(value: str | None = None) -> str:
    """Return the base config, with the key `command_guard` set to `value` if it is given."""
    return CONFIG if value is None else CONFIG + f"command_guard: {value}\n"


def use_hook(folder: Path, value: str) -> None:
    """Write the hook rendered with `value` into `folder`, and make `decide` run it."""
    global ACTIVE_HOOK
    ACTIVE_HOOK = folder / "command-guard.py"
    ACTIVE_HOOK.write_bytes(render_config(config(value))[HOOK])


def make_repo(folder: Path, branch: str) -> str:
    """Make a git repo in `folder` on `branch`, with one empty commit, and return its path."""
    folder.mkdir(parents=True)
    git = ["git", "-C", str(folder)]
    subprocess.run([*git, "init", "-b", branch], check=True, capture_output=True)
    subprocess.run([*git, *GIT_ID, "commit", "--allow-empty", "-m", "init"], check=True, capture_output=True)
    return str(folder)


def decide(command: str, cwd: str) -> str:
    """Run the hook on `command` in `cwd`. Return the permission decision, or "" for no output."""
    event = json.dumps({"tool_input": {"command": command}, "cwd": cwd})
    done = subprocess.run([sys.executable, str(ACTIVE_HOOK)], input=event, text=True, capture_output=True)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] if done.stdout.strip() else ""


class CommandGuardKeyTest(unittest.TestCase):
    def test_mode_is_none_by_default_and_the_value_otherwise(self) -> None:
        self.assertEqual(command_guard.mode({}), "none")
        self.assertEqual(command_guard.mode({"command_guard": "ask"}), "ask")

    def test_problems_are_empty_for_the_valid_values(self) -> None:
        for value in ({}, {"command_guard": "none"}, {"command_guard": "ask"}, {"command_guard": "deny"}):
            with self.subTest(value=value):
                self.assertEqual(command_guard.problems(value), [])

    def test_problems_has_one_entry_for_a_value_that_is_not_valid(self) -> None:
        for value in ("yes", True):
            with self.subTest(value=value):
                self.assertEqual(len(command_guard.problems({"command_guard": value})), 1)

    def test_branches_are_the_integration_and_main_branch(self) -> None:
        config_data = {"branches": {"integration": "dev", "main": "main"}}
        self.assertEqual(command_guard.branches(config_data), ["dev", "main"])


class CommandGuardRenderTest(unittest.TestCase):
    def test_absent_key_renders_no_hook_and_no_entry(self) -> None:
        files = render_config(config())
        self.assertNotIn(HOOK, files)
        self.assertNotIn("command-guard", files[SETTINGS].decode("utf-8"))

    def test_ask_renders_the_hook_and_the_bash_entry_and_keeps_protect_paths(self) -> None:
        files = render_config(config("ask"))
        self.assertIn(b'PROTECTED = ["dev", "main"]', files[HOOK])
        self.assertIn(b'PUSH = "ask"', files[HOOK])
        pre = json.loads(files[SETTINGS])["hooks"]["PreToolUse"]
        self.assertIn("Bash", [group["matcher"] for group in pre])
        self.assertTrue(any("protect-paths" in hook["command"] for group in pre for hook in group["hooks"]))

    def test_deny_renders_the_push_decision_deny(self) -> None:
        self.assertIn(b'PUSH = "deny"', render_config(config("deny"))[HOOK])


class CommandGuardHookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        use_hook(cls.folder, "ask")
        cls.feature = make_repo(cls.folder / "feature", "feature/x")

    def test_each_command_gets_the_decision_of_the_table(self) -> None:
        for command, decision in TABLE:
            with self.subTest(command=command):
                self.assertEqual(decide(command, self.feature), decision)

    def test_deny_turns_a_push_to_a_protected_branch_into_deny(self) -> None:
        use_hook(self.folder, "deny")
        self.addCleanup(use_hook, self.folder, "ask")
        self.assertEqual(decide("git push origin dev", self.feature), "deny")
        self.assertEqual(decide("git push --force origin feature/x", self.feature), "ask")

    def test_on_the_integration_branch_a_push_with_no_branch_or_with_head_asks(self) -> None:
        dev = make_repo(self.folder / "dev", "feature/x")
        subprocess.run(["git", "-C", dev, "checkout", "-b", "dev"], check=True, capture_output=True)
        for command in ("git push", "git push origin HEAD"):
            with self.subTest(command=command):
                self.assertEqual(decide(command, dev), "ask")

    def test_a_broken_input_exits_0_with_no_output(self) -> None:
        done = subprocess.run([sys.executable, str(ACTIVE_HOOK)], input="not json", text=True, capture_output=True)
        self.assertEqual((done.returncode, done.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
