"""D152: the adapter file run.yaml, the role runner, the journal, and `stone run` with a fake harness."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from stone import cli, framework_check, run_adapter, run_exec, run_journal

REAL = Path(__file__).resolve().parents[2] / "framework"
# The fake harness: argv is <role> <modes file>. A mode can set exit, fail_times, commit, dirty, or passes.
FAKE = """
import json, subprocess, sys
role, modes = sys.argv[1], json.load(open(sys.argv[2]))
mode = modes.get(role, {})
count = modes.setdefault("_calls", {}).get(role, 0)
modes["_calls"][role] = count + 1
json.dump(modes, open(sys.argv[2], "w"))
def git(*a): subprocess.run(["git", *a], check=True, capture_output=True)
if mode.get("commit"):
    open(mode["commit"], "w").write("x%d" % count); git("add", mode["commit"]); git("commit", "-q", "-m", "work")
if mode.get("dirty"): open("left.txt", "w").write("x")
if mode.get("passes"):
    data = json.load(open("docs/plans/t1.progress.json")); data["tasks"][0]["passes"] = True
    json.dump(data, open("docs/plans/t1.progress.json", "w"))
print(json.dumps({"keys": sorted(__import__("os").environ)}))
print(json.dumps({"type": "result", "result": "done", "cost_usd": 0.25, "turns": 3, "session": "s%d" % count}))
sys.exit(mode["exit"] if count >= mode.get("fail_times", 0) else 1)
"""


def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


class AdapterTest(unittest.TestCase):
    def test_problems(self):
        good = {"argv": ["h", "$prompt"], "env": {"A": "$role"}, "tools_from": "eval.yaml"}
        self.assertEqual(run_adapter.problems(good), [])
        for bad in ([], {}, {"argv": "h"}, {"argv": ["h"], "env": []}, {"argv": ["h"], "x": 1}, {"argv": ["h"], "parser": 3}):
            self.assertTrue(run_adapter.problems(bad), bad)

    def test_argv_expands_tools_and_fills_values(self):
        data = {"argv": ["h", "--agent", "$role", "--tools", "$tools", "--", "$prompt"]}
        self.assertEqual(run_adapter.argv(data, {"role": "tester", "prompt": "go"}, ["Read", "Edit"]),
                         ["h", "--agent", "tester", "--tools", "Read", "Edit", "--", "go"])

    def test_the_real_files_are_valid_and_a_missing_file_is_an_error(self):
        self.assertEqual(framework_check.check_run_files(REAL), [])
        data = run_adapter.load(REAL, "claude-code")
        self.assertIn("Read", run_adapter.tools_of(REAL, "claude-code", data, "tester"))
        with self.assertRaises(run_adapter.AdapterError):
            run_adapter.load(REAL, "nope")


class ExecTest(unittest.TestCase):
    def test_prompt_has_paths_and_the_task(self):
        task = {"id": "t1", "description": "Add it.", "test_steps": ["a", "b"]}
        text = run_exec.prompt("tester", "T9", {"tickets": {"source": "file", "path": "docs/{id}.txt"}}, "origin/dev", task)
        for part in ("docs/T9.txt", "docs/plans/T9.md", "t1: Add it.", "a; b", "origin/dev"):
            self.assertIn(part, text)

    def test_the_environment_has_no_token(self):
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x", "PATH": "/bin"}):
            env = run_exec.environment({"STONE_ROLE": "tester"})
        self.assertEqual((env["PATH"], env["STONE_ROLE"], "GH_TOKEN" in env), ("/bin", "tester", False))

    def test_model_of(self):
        config = {"model_profile": "claude-5"}
        self.assertEqual(run_exec.model_of(REAL, config, "claude-code", "tester", {}), "claude-sonnet-5-5")
        self.assertEqual(run_exec.model_of(REAL, config, "claude-code", "tester", {"tester": "m"}), "m")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name) / "repo"
        self.root.mkdir()
        fw = Path(self.folder.name) / "framework"
        (fw / "profiles").mkdir(parents=True)
        shutil.copy(REAL / "profiles/single-ticket.md", fw / "profiles")
        (fw / "adapters/fake").mkdir(parents=True)
        script = Path(self.folder.name) / "fake.py"
        script.write_text(FAKE)
        self.modes = Path(self.folder.name) / "modes.json"
        (fw / "adapters/fake/run.yaml").write_text(yaml.safe_dump({
            "argv": ["python3", str(script), "$role", str(self.modes)], "output_where": {"type": "result"},
            "output": {"cost_usd": "cost_usd", "turns": "turns", "session": "session"}}))
        self.fw = fw
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
        patcher = mock.patch.dict(os.environ, {**env, "GH_TOKEN": "secret"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t"), self.git("config", "user.email", "t@x")
        (self.root / ".cornerstone").mkdir()
        (self.root / ".cornerstone/config.yaml").write_text("harness: fake\nbranches: {integration: main}\n")
        (self.root / "docs/plans").mkdir(parents=True)
        (self.root / "docs/plans/t1.progress.json").write_text(json.dumps(
            {"id": "t1", "tasks": [{"id": "t1", "description": "d", "test_steps": [], "passes": False}]}))
        self.git("add", "-A"), self.git("commit", "-q", "-m", "start")
        self.addCleanup(self.folder.cleanup)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def start(self, modes, *extra):
        self.modes.write_text(json.dumps(modes))
        return run_cli("run", "single-ticket", "t1", "--root", str(self.root), "--framework", str(self.fw), *extra)

    def journal(self):
        return run_journal.read(run_journal.path_of(self.root, "t1"))

    def test_two_roles_run_then_g3_pauses(self):
        code, out = self.start({"implementer": {"exit": 0, "commit": "a.py"}, "tester": {"exit": 0, "commit": "b.py"}},
                               "--from", "build")
        self.assertEqual(code, 3)
        data = self.journal()
        self.assertEqual([s["state"] for s in data["steps"]], ["done", "done"])
        self.assertNotEqual(data["steps"][0]["head_before"], data["steps"][0]["head_after"])
        self.assertEqual((data["status"], data["stop"]["reason"], data["steps"][0]["cost_usd"]), ("paused", "gate", 0.25))
        self.assertNotIn("GH_TOKEN", Path(data["steps"][0]["log"]).read_text())
        self.assertIn("Paused at step 4", out)

    def test_a_harness_failure_runs_once_more_then_stops(self):
        code, _ = self.start({"implementer": {"exit": 0, "fail_times": 1, "commit": "a.py"}}, "--from", "build", "--to", "implementer")
        self.assertEqual((code, [s["state"] for s in self.journal()["steps"]]), (0, ["failed", "done"]))
        code, out = self.start({"implementer": {"exit": 1}}, "--from", "build", "--to", "implementer")
        self.assertEqual((code, self.journal()["stop"]["reason"]), (1, "harness"))

    def test_a_role_that_changes_passes_is_undone_and_stops(self):
        code, _ = self.start({"implementer": {"exit": 0, "passes": True, "commit": "a.py"}}, "--from", "build", "--to", "implementer")
        self.assertEqual((code, self.journal()["stop"]["reason"]), (1, "rule"))
        self.assertIn('"passes": false', (self.root / "docs/plans/t1.progress.json").read_text())

    def test_a_role_that_leaves_files_stops(self):
        code, _ = self.start({"implementer": {"exit": 0, "dirty": True}}, "--from", "build", "--to", "implementer")
        self.assertEqual((code, self.journal()["stop"]["reason"]), (1, "rule"))

    def test_the_run_cannot_start(self):
        (self.root / "left.txt").write_text("x")
        self.assertEqual(self.start({})[0], 2)
        os.remove(self.root / "left.txt")
        (self.root / ".cornerstone/config.yaml").write_text("harness: none\n")
        self.git("commit", "-qam", "x")
        self.assertEqual(self.start({})[0], 2)



if __name__ == "__main__":
    unittest.main()
