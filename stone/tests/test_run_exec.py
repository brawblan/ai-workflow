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
names = mode.get("commit")
name = names[count] if isinstance(names, list) else names
if name:
    open(name, "w").write("x%d" % count); git("add", name); git("commit", "-q", "-m", "work")
if mode.get("dirty"): open("left.txt", "w").write("x")
if mode.get("passes"):
    data = json.load(open("docs/plans/t1.progress.json")); data["tasks"][0]["passes"] = True
    json.dump(data, open("docs/plans/t1.progress.json", "w"))
print(json.dumps({"keys": sorted(__import__("os").environ)}))
print(json.dumps({"type": "result", "result": mode.get("result", "done"), "cost_usd": 0.25, "turns": 3, "session": "s%d" % count}))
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
        [shutil.copy(REAL / f"profiles/{name}.md", fw / "profiles") for name in ("single-ticket", "app-slice", "debugging", "refactor-migration")]
        (fw / "adapters/fake").mkdir(parents=True)
        script = Path(self.folder.name) / "fake.py"
        script.write_text(FAKE)
        self.modes = Path(self.folder.name) / "modes.json"
        (fw / "adapters/fake/run.yaml").write_text(yaml.safe_dump({
            "argv": ["python3", str(script), "$role", str(self.modes)], "output_where": {"type": "result"},
            "output": {"cost_usd": "cost_usd", "turns": "turns", "session": "session", "report": "result"}}))
        self.fw = fw
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
        patcher = mock.patch.dict(os.environ, {**env, "GH_TOKEN": "secret"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t"), self.git("config", "user.email", "t@x")
        (self.root / ".cornerstone").mkdir()
        (self.root / ".cornerstone/config.yaml").write_text("harness: fake\nbranches: {integration: main}\ncommits: {trailers: none}\n"
                                                           "commands: {all_checks: sh check.sh}\n")
        (self.root / "check.sh").write_text("test -f ok\n")
        (self.root / "docs/plans").mkdir(parents=True)
        (self.root / "docs/plans/t1.progress.json").write_text(json.dumps(
            {"id": "t1", "tasks": [{"id": "t1", "description": "d", "test_steps": [], "passes": False}]}))
        self.git("add", "-A"), self.git("commit", "-q", "-m", "start")
        self.git("init", "-q", "--bare", str(Path(self.folder.name) / "origin.git"))
        self.git("remote", "add", "origin", str(Path(self.folder.name) / "origin.git"))
        self.git("push", "-q", "origin", "main"), self.git("fetch", "-q", "origin")
        self.addCleanup(self.folder.cleanup)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def start(self, modes, *extra, profile="single-ticket"):
        self.modes.write_text(json.dumps(modes))
        return run_cli("run", profile, "t1", "--root", str(self.root), "--framework", str(self.fw), *extra)

    def journal(self):
        return run_journal.read(run_journal.path_of(self.root, "t1"))

    def test_two_roles_run_and_are_recorded(self):
        code, out = self.start({"implementer": {"exit": 0, "commit": "a.py"}, "tester": {"exit": 0, "commit": "b.py"}},
                               "--from", "build", "--to", "tester")
        self.assertEqual(code, 0)
        data = self.journal()
        self.assertEqual([s["state"] for s in data["steps"]], ["done", "done"])
        self.assertNotEqual(data["steps"][0]["head_before"], data["steps"][0]["head_after"])
        self.assertEqual((data["status"], data["steps"][0]["cost_usd"]), ("done", 0.25))
        self.assertNotIn("GH_TOKEN", Path(data["steps"][0]["log"]).read_text())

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


    # S9c: G3, the loop, passes, the lock, and resume

    def app_slice(self, modes, *extra):
        return self.start(modes, "--from", "build", "--to", "G3", "--task", "t1", *extra, profile="app-slice")

    def passes(self):
        return json.loads((self.root / "docs/plans/t1.progress.json").read_text())["tasks"][0]["passes"]

    def test_g3_passes_and_the_runner_sets_passes(self):
        code, _ = self.app_slice({"implementer": {"exit": 0, "commit": "ok"}, "tester": {"exit": 0, "commit": "b.py"}})
        self.assertEqual((code, self.passes(), self.journal()["steps"][-1]["result"]), (0, True, "pass"))

    def test_a_failed_g3_starts_the_fixer_then_passes(self):
        code, _ = self.app_slice({"implementer": {"exit": 0, "commit": ["a.py", "ok"]}, "tester": {"exit": 0, "commit": "b.py"}})
        kinds = [(s["kind"], s["state"]) for s in self.journal()["steps"]]
        self.assertEqual((code, self.passes(), kinds), (0, True, [("role", "done"), ("role", "done"), ("checks", "done"),
                                                                    ("role", "done"), ("checks", "done")]))

    def test_the_loop_cap_stops_and_keeps_passes_false(self):
        code, out = self.app_slice({"implementer": {"exit": 0, "commit": ["a.py", "c.py", "d.py"]},
                                    "tester": {"exit": 0, "commit": "b.py"}}, "--max-loops", "2")
        self.assertEqual((code, self.passes(), self.journal()["stop"]["reason"]), (1, False, "loop_cap"))
        self.assertEqual(len([s for s in self.journal()["steps"] if s["kind"] == "checks"]), 2)

    def test_resume_skips_what_is_done_and_counts_the_loops(self):
        modes = {"implementer": {"exit": 0, "commit": ["a.py", "c.py"]}, "tester": {"exit": 0, "commit": "b.py"}}
        self.assertEqual(self.app_slice(modes, "--max-loops", "2")[0], 1)
        (self.root / "ok").write_text("x"), self.git("add", "ok"), self.git("commit", "-q", "-m", "fix")
        broken = {"implementer": {"exit": 1}, "tester": {"exit": 1}}  # a resume must not start them again
        code, out = self.app_slice(broken, "--resume")
        self.assertEqual((code, self.passes(), "_calls" in json.loads(self.modes.read_text())), (0, True, False))
        self.assertIn("done before", out)

    def test_resume_needs_a_journal_and_a_lock_stops_a_second_run(self):
        self.assertEqual(self.start({}, "--resume")[0], 2)
        path = run_journal.path_of(self.root, "t1")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_suffix(".lock").write_text(str(os.getpid()))
        code, out = self.start({}, "--from", "build")
        self.assertEqual(code, 2)
        self.assertIn("runs this ticket", out)

    def test_the_reviewer_with_a_high_finding_stops_the_run(self):
        code, _ = self.start({"reviewer": {"exit": 0, "result": "Finding: severity high, a missing test."}},
                             "--from", "review", "--to", "review")
        self.assertEqual((code, self.journal()["stop"]["reason"]), (1, "failure"))

    def test_g1_check_pauses_on_a_ticket_that_is_not_ready(self):
        (self.root / ".cornerstone/config.yaml").write_text(
            "harness: fake\ntickets: {source: file, path: 'docs/{id}.txt'}\n")
        self.git("commit", "-qam", "tickets")
        code, out = self.start({}, "--to", "implementer")
        self.assertEqual(code, 3)
        self.assertIn("not ready", out)

    # S9e: the expect step

    def test_expect_fail_is_met_when_the_tester_test_fails(self):
        code, _ = self.start({"tester": {"exit": 0, "commit": "b.py"}}, "--from", "tester", "--to", "expect:fail",
                             profile="debugging")
        self.assertEqual((code, self.journal()["steps"][-1]["result"]), (0, "met"))

    def test_expect_fail_stops_the_run_when_the_checks_pass(self):
        code, out = self.start({"tester": {"exit": 0, "commit": "ok"}}, "--from", "tester", "--to", "investigator",
                               profile="debugging")
        self.assertEqual((code, self.journal()["stop"]["reason"], self.journal()["steps"][-1]["result"]),
                         (1, "failure", "unmet"))
        self.assertIn("triage", out)

    def test_expect_pass_stops_the_run_when_the_checks_fail(self):
        code, out = self.start({"tester": {"exit": 0, "commit": "b.py"}}, "--from", "tester", "--to", "expect:pass",
                               profile="refactor-migration")
        self.assertEqual((code, self.journal()["stop"]["reason"]), (1, "failure"))
        self.assertIn("old code", out)

    def test_expect_pass_is_met_and_a_resume_skips_it(self):
        modes = {"tester": {"exit": 0, "commit": "ok"}}
        args = ("--from", "tester", "--to", "planner")
        self.assertEqual(self.start(modes, *args, profile="refactor-migration")[0], 3)
        code, out = self.start({"tester": {"exit": 1}}, *args, "--resume", profile="refactor-migration")
        self.assertEqual(code, 3)
        self.assertEqual(out.count("done before"), 2)


if __name__ == "__main__":
    unittest.main()
