"""D150: the `run` key of a profile, the step list, the progress file, the journal, and `stone run`."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from stone import cli, framework_check, run_journal, run_plan

FRAMEWORK = Path(__file__).resolve().parents[2] / "framework"
ROLES = ["shaper", "planner", "implementer", "tester", "reviewer"]
GATES = {"G1": "human", "G2": "human", "G3": "required", "G4": "human", "G5": "if-needed"}


def profile(steps):
    return {"id": "x", "roles": ROLES, "gates": GATES, "run": steps}


GOOD = [{"role": "implementer"}, {"role": "tester"}, {"checks": "G3", "on_fail": "implementer"},
        {"role": "reviewer"}, {"gate": "G4"}]


def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


class ProblemsTest(unittest.TestCase):
    def test_a_profile_with_no_key_has_no_problem(self):
        self.assertEqual(run_plan.problems({"roles": ROLES}), [])

    def test_a_good_key_passes(self):
        self.assertEqual(run_plan.problems(profile(GOOD)), [])

    def test_each_group_passes(self):
        steps = [{"each": "task", "steps": GOOD[:3]}, {"role": "reviewer"}]
        self.assertEqual(run_plan.problems(profile(steps)), [])

    def test_bad_keys_fail(self):
        cases = {
            "not a list": "implementer",
            "unknown kind": [{"stage": "build"}],
            "two kinds": [{"role": "tester", "gate": "G4"}],
            "role not in roles": [{"role": "investigator"}],
            "G5 gate": GOOD + [{"gate": "G5"}],
            "G3 as a gate": GOOD + [{"gate": "G3"}],
            "checks is not G3": [{"checks": "G1", "on_fail": "implementer"}],
            "checks has no on_fail": [{"checks": "G3"}],
            "nested each": [{"each": "task", "steps": [{"each": "task", "steps": GOOD}]}],
            "each over something else": [{"each": "file", "steps": GOOD}],
            "unknown extra key": [{"role": "tester", "when": "x"}],
        }
        for name, steps in cases.items():
            with self.subTest(name):
                self.assertTrue(run_plan.problems(profile(steps)), name)

    def test_a_listed_role_must_run(self):
        found = run_plan.problems(profile([{"role": "implementer"}, {"role": "reviewer"}]))
        self.assertEqual(len(found), 1)
        self.assertIn("tester", found[0])

    def test_a_gate_must_be_in_the_profile(self):
        data = profile(GOOD)
        data["gates"] = {name: value for name, value in GATES.items() if name != "G4"}
        self.assertTrue(run_plan.problems(data))

    def test_the_profiles_of_the_framework_pass_stone_check(self):
        findings = framework_check.check_profiles(FRAMEWORK)
        self.assertEqual(findings, [])


class ExpandTest(unittest.TestCase):
    def test_a_straight_profile(self):
        steps = run_plan.expand(profile(GOOD), None)
        self.assertEqual([step.n for step in steps], [1, 2, 3, 4, 5])
        self.assertEqual([step.kind for step in steps], ["role", "role", "checks", "role", "gate"])
        self.assertEqual(steps[2].on_fail, "implementer")

    def test_each_repeats_for_each_task(self):
        data = profile([{"each": "task", "steps": GOOD[:3]}, {"role": "reviewer"}])
        steps = run_plan.expand(data, ["t1", "t2"])
        self.assertEqual([(s.task, s.name) for s in steps],
                         [("t1", "implementer"), ("t1", "tester"), ("t1", "G3"),
                          ("t2", "implementer"), ("t2", "tester"), ("t2", "G3"), (None, "reviewer")])

    def test_each_shows_once_with_no_task_list(self):
        data = profile([{"each": "task", "steps": GOOD[:2]}])
        self.assertEqual(len(run_plan.expand(data, None)), 2)

    def test_the_interactive_roles(self):
        step = run_plan.expand(profile([{"role": "planner"}]), None)[0]
        self.assertTrue(step.interactive)

    def test_select_by_role_gate_and_stage(self):
        steps = run_plan.expand(profile(GOOD), None)
        self.assertEqual([s.name for s in run_plan.select(steps, "tester", "reviewer", None)],
                         ["tester", "G3", "reviewer"])
        self.assertEqual([s.name for s in run_plan.select(steps, "build", "test", None)], ["implementer", "tester"])
        self.assertEqual([s.name for s in run_plan.select(steps, "verify", "verify", None)], ["G3"])
        self.assertEqual(run_plan.select(steps, "G4", None, None)[0].name, "G4")

    def test_select_refuses_an_unknown_name_and_a_task_with_no_tasks(self):
        steps = run_plan.expand(profile(GOOD), None)
        with self.assertRaises(run_plan.RunPlanError):
            run_plan.select(steps, "deploy", None, None)
        with self.assertRaises(run_plan.RunPlanError):
            run_plan.select(steps, None, None, "t1")

    def test_select_one_task(self):
        data = profile([{"each": "task", "steps": GOOD[:3]}, {"role": "reviewer"}])
        steps = run_plan.expand(data, ["t1", "t2"])
        chosen = run_plan.select(steps, None, None, "t2")
        self.assertEqual({s.task for s in chosen}, {"t2", None})


class ProgressFileTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "t.progress.json"
        self.tasks = [{"id": "t1", "description": "A", "test_steps": ["x"], "passes": False},
                      {"id": "t2", "description": "B", "test_steps": [], "passes": False}]

    def tearDown(self):
        self.folder.cleanup()

    def save(self, tasks):
        self.path.write_text(json.dumps({"id": "t", "tasks": tasks}))

    def test_read_a_valid_file(self):
        self.save(self.tasks)
        self.assertEqual([t["id"] for t in run_plan.read_progress(self.path)], ["t1", "t2"])

    def test_read_refuses_bad_files(self):
        with self.assertRaises(run_plan.RunPlanError):
            run_plan.read_progress(self.path)  # missing
        self.path.write_text("{")
        with self.assertRaises(run_plan.RunPlanError):
            run_plan.read_progress(self.path)
        for bad in ([], [self.tasks[0], self.tasks[0]], [{"id": "a", "description": "d", "test_steps": [], "passes": "yes"}]):
            self.save(bad)
            with self.assertRaises(run_plan.RunPlanError):
                run_plan.read_progress(self.path)

    def test_set_passes_changes_one_task_and_keeps_the_rest(self):
        self.save(self.tasks)
        run_plan.set_passes(self.path, "t2", True)
        data = json.loads(self.path.read_text())
        self.assertEqual([t["passes"] for t in data["tasks"]], [False, True])
        self.assertEqual(list(data["tasks"][0]), ["id", "description", "test_steps", "passes"])
        self.assertEqual(data["id"], "t")
        self.assertFalse(list(self.path.parent.glob("*.tmp")))

    def test_set_passes_refuses_an_unknown_task(self):
        self.save(self.tasks)
        with self.assertRaises(run_plan.RunPlanError):
            run_plan.set_passes(self.path, "t9", True)

    def test_the_path_follows_paths_plans(self):
        root = Path("/r")
        self.assertEqual(run_plan.progress_path(root, {}, "a"), root / "docs/plans/a.progress.json")
        config = {"paths": {"plans": "plans/{id}/"}}
        self.assertEqual(run_plan.progress_path(root, config, "a"), root / "plans/a/a.progress.json")


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)

    def tearDown(self):
        self.folder.cleanup()

    def test_the_journal_is_in_the_git_directory(self):
        path = run_journal.path_of(self.root, "t1")
        self.assertEqual(path.parent.resolve(), (self.root / ".git/cornerstone/run").resolve())

    def test_write_then_read(self):
        path = run_journal.path_of(self.root, "t1")
        data = run_journal.new("t1", {"id": "single-ticket", "version": "0.3.0"}, "origin/dev", "b", "claude-code", "1.12.0")
        data["steps"].append({"n": 1, "kind": "role", "role": "implementer", "state": "done", "cost_usd": 0.5})
        run_journal.write(path, data)
        self.assertEqual(run_journal.read(path), data)
        self.assertFalse(list(path.parent.glob("*.tmp")))
        self.assertIn("Cost so far: 0.50 USD.", run_journal.summary(data))

    def test_no_file_is_none_and_a_bad_file_is_an_error(self):
        path = run_journal.path_of(self.root, "t1")
        self.assertIsNone(run_journal.read(path))
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"version": 9, "status": "done", "steps": []}))
        with self.assertRaises(run_journal.JournalError):
            run_journal.read(path)
        path.write_text("{")
        with self.assertRaises(run_journal.JournalError):
            run_journal.read(path)

    def test_a_folder_that_is_not_a_repo_is_an_error(self):
        with tempfile.TemporaryDirectory() as other:
            with self.assertRaises(run_journal.JournalError):
                run_journal.path_of(Path(other), "t1")


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "docs/plans").mkdir(parents=True)

    def tearDown(self):
        self.folder.cleanup()

    def run_it(self, *argv):
        return run_cli("run", "--root", str(self.root), "--framework", str(FRAMEWORK), *argv)

    def test_dry_run_of_single_ticket(self):
        code, out = self.run_it("single-ticket", "t1", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("6 step(s)", out)
        self.assertIn("role implementer", out)
        self.assertIn("pause: a person decides", out)

    def test_dry_run_expands_each_task(self):
        plan = {"id": "t1", "tasks": [{"id": "a", "description": "A", "test_steps": [], "passes": False},
                                       {"id": "b", "description": "B", "test_steps": [], "passes": False}]}
        (self.root / "docs/plans/t1.progress.json").write_text(json.dumps(plan))
        code, out = self.run_it("app-slice", "t1", "--dry-run", "--task", "b")
        self.assertEqual(code, 0)
        self.assertIn("task b", out)
        self.assertNotIn("task a", out)
        self.assertIn("interactive", out)

    def test_dry_run_with_no_progress_file_says_so(self):
        code, out = self.run_it("app-slice", "t1", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("no file yet", out)

    def test_from_and_to_take_a_stage(self):
        code, out = self.run_it("single-ticket", "t1", "--dry-run", "--from", "build", "--to", "test")
        self.assertEqual(code, 0)
        self.assertIn("2 step(s)", out)

    def test_a_run_without_dry_run_starts_nothing(self):
        code, out = self.run_it("single-ticket", "t1")
        self.assertEqual(code, 2)
        self.assertIn("run.yaml", out)

    def test_a_profile_with_no_key_and_an_unknown_profile_exit_2(self):
        for name in ("debugging", "nope"):
            code, out = self.run_it(name, "t1", "--dry-run")
            self.assertEqual(code, 2, name)
            self.assertIn("stone run:", out)

    def test_run_status(self):
        code, out = run_cli("run-status", "t1", "--root", str(self.root))
        self.assertEqual((code, out.strip()), (0, "No run of t1 has started."))
        plan = {"id": "t1", "tasks": [{"id": "a", "description": "A", "test_steps": [], "passes": True}]}
        (self.root / "docs/plans/t1.progress.json").write_text(json.dumps(plan))
        data = run_journal.new("t1", {"id": "app-slice"}, "origin/dev", "b", "claude-code", "1.12.0")
        run_journal.write(run_journal.path_of(self.root, "t1"), data)
        code, out = run_cli("run-status", "t1", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("task a: passes true", out)
        self.assertIn("Run of t1 (app-slice): running.", out)


if __name__ == "__main__":
    unittest.main()
