"""Tests for check K27, "required tests": `stone check-tests`, the `testing` key, the `stone verify`
step, and the G3 workflow step. Each test builds a temp git repo. The tests need git."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import cli, framework_check, render, verify

FRAMEWORK = Path(__file__).resolve().parents[2] / "framework"
CONFIG = ".cornerstone/config.yaml"
STRATEGY = "docs/testing-strategy.md"
WORKFLOW = ".github/workflows/cornerstone-checks.yml"
STEP = "K27 required tests"
BASE = """framework_version: "{version}"
harness: claude-code
model_profile: claude-5
profiles: [single-ticket]
branches: {{integration: dev, main: main}}
commands:
  install: pip install .
  test_unit: python -m unittest
  all_checks: make check
paths:
  tests: [tests/]
  checks: [.github/workflows/, .cornerstone/checks/]
  plans: docs/plans/
owners: {{default: octocat}}
packs: none
"""
ROW = ("export.R1", "A user can export", "unit")


def strategy(*rows: tuple[str, str, str], approved: str | None = "2026-12-01", tail: str = "") -> str:
    """Return the text of a strategy file. approved=None leaves the key out."""
    front = "owner: octocat\n" + ("" if approved is None else f"approved: {approved}\n")
    table = "".join(f"| {' | '.join(row)} |\n" for row in rows)
    return (f"---\n{front}---\n\n# Testing strategy\n\n## Required behavior\n\n"
            f"| ID | Behavior | Test type |\n| --- | --- | --- |\n{table}\n{tail}")


def delta(*changes: tuple[str, str]) -> str:
    """Return a spec delta with one section for each (operation, ID)."""
    parts = []
    for op, req in changes:
        body = "" if op == "REMOVED" else "\n### Scenario: basic\n- WHEN it runs\n- THEN it works\n"
        parts.append(f"## {op} {req}: A title\n{body}")
    return "\n".join(parts)


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.git("config", "commit.gpgsign", "false")
        self.config()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                              text=True).stdout.strip()

    def put(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def config(self, extra: str = "", version: str = "1.14.0") -> None:
        self.put(CONFIG, BASE.format(version=version) + extra)

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def run_check(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = cli.main(["check-tests", "--root", str(self.root), *args])
            except SystemExit as error:  # argparse: the command or an option is missing
                self.fail(f"the CLI refused the arguments ({error.code}): {out.getvalue()}")
        return code, out.getvalue()

    def check(self, *args: str) -> tuple[int, str]:
        self.commit()
        return self.run_check(*args)

    def assert_passes(self, result: tuple[int, str]) -> None:
        self.assertEqual(result[0], 0, result[1])

    def assert_notice(self, result: tuple[int, str]) -> None:
        self.assert_passes(result)
        self.assertIn("notice", result[1].lower())

    def assert_finding(self, result: tuple[int, str], *needles: str) -> None:
        self.assertEqual(result[0], 1, result[1])
        for needle in ("K27", *needles):
            self.assertIn(needle, result[1])


class ConfigKeyTests(Repo):
    def test_none_is_off_even_with_a_missing_test(self) -> None:
        self.config("testing: none\n")
        self.put(STRATEGY, strategy(ROW))
        self.assert_notice(self.check())

    def test_default_is_on(self) -> None:
        self.config("testing: default\n")
        self.put(STRATEGY, strategy(ROW))
        self.assert_finding(self.check(), "export.R1")

    def test_another_value_cannot_run(self) -> None:
        for value in ("off", "strict", "[unit]"):
            with self.subTest(value=value):
                self.config(f"testing: {value}\n")
                code, out = self.check()
                self.assertEqual(code, 2, out)

    def test_config_that_is_not_yaml_cannot_run(self) -> None:
        self.put(CONFIG, "testing: [\n")
        code, out = self.check()
        self.assertEqual(code, 2, out)

    def test_stone_check_reports_a_bad_value_only(self) -> None:
        def messages() -> list[str]:
            return [f.message for f in framework_check.check_config(self.root, FRAMEWORK)
                    if "testing" in f.message]

        for extra in ("", "testing: default\n", "testing: none\n"):
            with self.subTest(extra=extra):
                self.config(extra)
                self.assertEqual(messages(), [])
        self.config("testing: strict\n")
        self.assertTrue(messages())


class ApprovalTests(Repo):
    def test_no_strategy_file_is_a_notice(self) -> None:
        self.assert_notice(self.check())

    def test_not_approved_is_a_notice_even_with_bad_rows(self) -> None:
        for approved in (None, "", '""', "yes", "pending", '"12/01/2026"', '"2026-13-40"', "2026-13-40"):
            with self.subTest(approved=approved):
                self.put(STRATEGY, strategy(ROW, ("BAD", "x", "smoke"), approved=approved))
                self.assert_notice(self.check())

    def test_a_quoted_or_unquoted_date_is_approved(self) -> None:
        for approved in ("2026-12-01", '"2026-12-01"', "'2026-12-01'"):
            with self.subTest(approved=approved):
                self.put(STRATEGY, strategy(ROW, approved=approved))
                self.assert_finding(self.check(), "export.R1")


class TableTests(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.put("tests/test_a.py", "def test_export_r1():\n    pass\n")

    def test_each_of_the_five_types_passes(self) -> None:
        kinds = ("unit", "end-to-end", "property", "differential", "eval")
        rows = [(f"export.R{n}", "b", kind) for n, kind in enumerate(kinds, 1)]
        self.put("tests/test_b.py", "".join(f"# export_r{n}\n" for n in range(1, 6)))
        self.put(STRATEGY, strategy(*rows))
        self.assert_passes(self.check())

    def test_a_bad_id_is_a_finding(self) -> None:
        for bad in ("Export.R1", "export.R0", "export.R01", "export-R1", "1export.R1", "export.r2"):
            with self.subTest(bad=bad):
                self.put(STRATEGY, strategy(ROW, (bad, "b", "unit")))
                self.assert_finding(self.check(), bad)

    def test_a_bad_type_is_a_finding(self) -> None:
        self.put(STRATEGY, strategy(("export.R1", "b", "smoke")))
        self.assert_finding(self.check(), "smoke")

    def test_a_repeated_id_is_a_finding(self) -> None:
        self.put(STRATEGY, strategy(ROW, ROW))
        self.assert_finding(self.check(), "export.R1")

    def test_no_rows_is_a_finding(self) -> None:
        for text in (strategy(), "---\napproved: 2026-12-01\n---\n\n# Testing strategy\n"):
            with self.subTest(text=text):
                self.put(STRATEGY, text)
                self.assert_finding(self.check())

    def test_tables_under_other_headings_are_not_rows(self) -> None:
        other = ("## Skipped test types\n\n| ID | Behavior | Test type |\n| --- | --- | --- |\n"
                 "| other.R9 | not required | eval |\n| Mutation | too slow | none |\n")
        self.put(STRATEGY, strategy(ROW, tail=other))
        self.assert_passes(self.check())
        self.put(STRATEGY, strategy(tail=other))
        self.assert_finding(self.check())


class TokenTests(Repo):
    def with_test(self, text: str, req: str = "export.R1", path: str = "tests/test_a.py") -> tuple[int, str]:
        self.put(STRATEGY, strategy((req, "b", "unit")))
        self.put(path, text)
        return self.check()

    def test_names_that_satisfy_the_id(self) -> None:
        for text in ("def test_export_r1():\n", "def test_export_r1_x():\n", 'it("export_r1: works")\n',
                     "def test_EXPORT_R1():\n", "# Export_R1\n", "export_r1\n"):
            with self.subTest(text=text):
                self.assert_passes(self.with_test(text))

    def test_names_that_do_not_satisfy_the_id(self) -> None:
        for text in ("def test_export_r10():\n", "def test_user_export_r1():\n", "user_export_r1\n",
                     "reexport_r1\n", "export.R1\n", "export-r1\n"):
            with self.subTest(text=text):
                self.assert_finding(self.with_test(text), "export.R1")

    def test_a_word_that_ends_in_test_does_not_satisfy_the_id(self) -> None:
        for text in ("def test_latest_export_r1():\n", "latest_export_r1\n"):
            with self.subTest(text=text):
                self.assert_finding(self.with_test(text), "export.R1")

    def test_a_hyphen_in_the_capability_becomes_an_underscore(self) -> None:
        self.assert_passes(self.with_test("def test_user_export_r1():\n", "user-export.R1"))

    def test_the_finding_names_only_the_missing_id(self) -> None:
        self.put(STRATEGY, strategy(ROW, ("export.R2", "b", "unit")))
        self.put("tests/test_a.py", "def test_export_r1():\n")
        result = self.check()
        self.assert_finding(result, "export.R2")
        self.assertNotIn("export.R1", result[1])

    def test_a_file_outside_the_test_paths_does_not_count(self) -> None:
        self.assert_finding(self.with_test("def test_export_r1():\n", path="src/test_a.py"), "export.R1")

    def test_a_file_that_git_does_not_track_does_not_count(self) -> None:
        self.put(STRATEGY, strategy(ROW))
        self.commit()
        self.put("tests/test_a.py", "def test_export_r1():\n")
        self.assert_finding(self.run_check(), "export.R1")

    def test_github_format_gives_an_error_annotation(self) -> None:
        self.put(STRATEGY, strategy(ROW))
        result = self.check("--format", "github")
        self.assert_finding(result, "export.R1", "::error ")


class DeltaTests(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.put(STRATEGY, strategy(ROW))
        self.put("tests/test_a.py", "def test_export_r1():\n")

    def change(self, *changes: tuple[str, str], path: str = "docs/plans/t1.spec.md") -> str:
        """Commit the base, then commit a delta. Return the base commit."""
        base = self.commit()
        self.put(path, delta(*changes))
        self.commit()
        return base

    def test_added_and_modified_need_a_test(self) -> None:
        base = self.change(("ADDED", "billing.R1"), ("MODIFIED", "billing.R2"))
        self.assert_finding(self.run_check("--base", base), "billing.R1", "billing.R2")

    def test_added_and_modified_with_tests_pass(self) -> None:
        self.put("tests/test_b.py", "def test_billing_r1():\n\ndef test_billing_r2():\n")
        base = self.change(("ADDED", "billing.R1"), ("MODIFIED", "billing.R2"))
        self.assert_passes(self.run_check("--base", base))

    def test_removed_needs_no_test(self) -> None:
        base = self.change(("REMOVED", "billing.R1"))
        self.assert_passes(self.run_check("--base", base))

    def test_without_base_the_delta_adds_nothing(self) -> None:
        self.change(("ADDED", "billing.R1"))
        self.assert_passes(self.run_check())

    def test_a_delta_that_the_diff_does_not_change_adds_nothing(self) -> None:
        self.put("docs/plans/old.spec.md", delta(("ADDED", "billing.R1")))
        base = self.commit()
        self.put("src/code.txt", "x\n")
        self.commit()
        self.assert_passes(self.run_check("--base", base))

    def test_a_delta_changed_only_on_the_base_branch_adds_nothing(self) -> None:
        self.commit()
        self.git("checkout", "-q", "-b", "feature")
        self.put("src/code.txt", "x\n")
        self.commit()
        self.git("checkout", "-q", "main")
        self.put("docs/plans/other.spec.md", delta(("ADDED", "billing.R1")))
        self.commit()
        self.git("checkout", "-q", "feature")
        self.assert_passes(self.run_check("--base", "main"))

    def test_the_plans_folder_comes_from_the_config(self) -> None:
        self.put(CONFIG, BASE.format(version="1.14.0").replace("docs/plans/", "design/"))
        base = self.change(("ADDED", "billing.R1"), path="design/t1.spec.md")
        self.assert_finding(self.run_check("--base", base), "billing.R1")

    def test_a_bad_base_ref_cannot_run(self) -> None:
        self.commit()
        code, out = self.run_check("--base", "no-such-ref")
        self.assertEqual(code, 2, out)


class RemovedApprovalTests(Repo):
    def approved_base(self) -> str:
        """Commit an approved strategy on main, then cut the branch `feature`. Return the commit."""
        self.put(STRATEGY, strategy(ROW))
        self.put("tests/test_a.py", "def test_export_r1():\n")
        base = self.commit()
        self.git("checkout", "-q", "-b", "feature")
        return base

    def test_deleting_an_approved_strategy_is_a_finding(self) -> None:
        base = self.approved_base()
        (self.root / STRATEGY).unlink()
        self.assert_finding(self.check("--base", base), STRATEGY)

    def test_emptying_the_approved_date_is_a_finding(self) -> None:
        base = self.approved_base()
        for approved in ("", '""', None):
            with self.subTest(approved=approved):
                self.put(STRATEGY, strategy(ROW, approved=approved))
                self.assert_finding(self.check("--base", base), STRATEGY)

    def test_front_matter_that_stops_being_yaml_removes_the_approval(self) -> None:
        base = self.approved_base()
        self.put(STRATEGY, strategy(ROW, approved="["))
        self.assert_finding(self.check("--base", base), STRATEGY)

    def test_the_merge_base_counts_when_the_base_branch_dropped_the_strategy_later(self) -> None:
        self.approved_base()
        (self.root / STRATEGY).unlink()
        self.commit()
        self.git("checkout", "-q", "main")
        (self.root / STRATEGY).unlink()
        self.put("other.txt", "a change of its own, so the two commits differ\n")
        self.commit()
        self.git("checkout", "-q", "feature")
        self.assert_finding(self.run_check("--base", "main"), STRATEGY)

    def test_a_strategy_approved_on_the_base_after_the_cut_passes(self) -> None:
        for name, at_cut in (("no file", None), ("not approved", strategy(ROW, approved=None))):
            with self.subTest(name):
                self.git("checkout", "-q", "--orphan", f"main-{len(name)}")
                self.git("rm", "-q", "-r", "-f", "--cached", "--ignore-unmatch", ".")
                (self.root / STRATEGY).unlink(missing_ok=True)
                if at_cut:
                    self.put(STRATEGY, at_cut)
                self.commit()
                main = self.git("branch", "--show-current")
                self.git("checkout", "-q", "-b", f"feature-{len(name)}")
                self.put("src/code.txt", f"{name}\n")
                self.commit()
                self.git("checkout", "-q", main)
                self.put(STRATEGY, strategy(ROW))
                self.commit()
                self.git("checkout", "-q", f"feature-{len(name)}")
                self.assert_notice(self.run_check("--base", main))


class InvalidInputTests(Repo):
    def test_front_matter_that_is_not_yaml_is_a_notice(self) -> None:
        self.put(STRATEGY, strategy(ROW, approved="["))
        self.assert_notice(self.check())

    def test_front_matter_that_is_not_yaml_on_the_base_too_is_a_notice(self) -> None:
        self.put(STRATEGY, strategy(ROW, approved="["))
        base = self.commit()
        self.put("src/code.txt", "x\n")
        self.assert_notice(self.check("--base", base))

    def test_a_glob_that_is_not_valid_cannot_run(self) -> None:
        module = FRAMEWORK / "adapters/shared/templates/lib/path_match.py"
        self.put(".cornerstone/lib/path_match.py", module.read_text(encoding="utf-8"))
        self.put(CONFIG, BASE.format(version="1.14.0").replace("tests: [tests/]", 'tests: ["tests/["]'))
        self.put(STRATEGY, strategy(ROW))
        self.put("tests/test_a.py", "def test_export_r1():\n")
        code, out = self.check()
        self.assertEqual(code, 2, out)
        self.assertNotIn("Traceback", out)

    def test_a_changed_delta_with_no_scenario_is_a_finding(self) -> None:
        self.put(STRATEGY, strategy(ROW))
        self.put("tests/test_a.py", "def test_export_r1():\n\ndef test_billing_r1():\n")
        base = self.commit()
        self.put("docs/plans/t1.spec.md", "## ADDED billing.R1: A title\n")
        self.assert_finding(self.check("--base", base), "docs/plans/t1.spec.md", "billing.R1")


class SectionTests(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.put("tests/test_a.py", "def test_export_r1():\n")

    def assert_second_table_counts(self, between: str) -> None:
        """A second table after `between` is still in the section, and its header is not a row."""
        second = f"{between}\n\n| ID | Behavior | Test type |\n| --- | --- | --- |\n| export.R2 | b | unit |\n"
        self.put(STRATEGY, strategy(ROW, tail=second))
        result = self.check()
        self.assert_finding(result, "export.R2", "1 finding(s)")
        self.put("tests/test_b.py", "def test_export_r2():\n")
        self.assert_passes(self.check())
        (self.root / "tests/test_b.py").unlink()

    def test_a_hash_line_in_a_code_fence_does_not_end_the_section(self) -> None:
        for between in ("```sh\n# run it\n```", "~~~\n## not a heading\n~~~"):
            with self.subTest(between=between):
                self.assert_second_table_counts(between)

    def test_a_sub_heading_does_not_end_the_section(self) -> None:
        self.assert_second_table_counts("### Billing")

    def test_the_header_of_a_second_table_is_not_a_row(self) -> None:
        self.assert_second_table_counts("More behaviors.")

    def test_a_data_row_followed_by_a_thematic_break_is_a_row(self) -> None:
        for rows, missing in (((ROW, ("export.R2", "b", "unit")), "export.R2"),
                              ((("export.R3", "b", "unit"),), "export.R3")):
            with self.subTest(missing=missing):
                text = strategy(*rows).replace("| unit |\n\n", "| unit |\n---\n")
                self.assertIn("| unit |\n---\n", text)
                self.put(STRATEGY, text)
                self.assert_finding(self.check(), missing, "1 finding(s)")

    def test_a_short_delimiter_row_gives_no_finding(self) -> None:
        text = strategy(ROW).replace("| --- | --- | --- |", "|--|--|--|")
        self.assertIn("|--|--|--|", text)
        self.put(STRATEGY, text)
        self.assert_passes(self.check())

    def test_a_fence_line_inside_another_fence_does_not_open_or_close_one(self) -> None:
        for between in ("````md\n```\n````", "```sh\n~~~\n```"):
            with self.subTest(between=between):
                self.assert_second_table_counts(between)


class VerifyStepTests(Repo):
    def steps(self, change: str, extra: str = "", with_file: bool = True) -> list[verify.Step]:
        self.config(extra)
        if with_file:
            self.put(STRATEGY, strategy(ROW))
        base = self.commit()
        self.put(change, "x\n")
        self.commit()
        self.base = base
        return verify.plan(self.root, yaml.safe_load((self.root / CONFIG).read_text()), base)[0]

    def test_code_and_docs_changes_get_one_step(self) -> None:
        for change in ("src/code.txt", "docs/guide.md"):
            with self.subTest(change=change):
                found = [s for s in self.steps(change) if s.name == "K27 tests"]
                self.assertEqual(len(found), 1)
                self.assertIn(f"check-tests --base {self.base}", found[0].command)

    def test_no_file_or_none_adds_no_step(self) -> None:
        cases = {"code, no file": ("src/code.txt", "", False),
                 "docs, no file": ("docs/guide.md", "", False),
                 "code, none": ("src/code.txt", "testing: none\n", True),
                 "docs, none": ("docs/guide.md", "testing: none\n", True)}
        for name, (change, extra, with_file) in cases.items():
            with self.subTest(name):
                steps = self.steps(change, extra, with_file)
                self.assertTrue(steps)
                self.assertNotIn("K27 tests", [s.name for s in steps])

    def test_a_change_that_deletes_the_strategy_gets_the_step(self) -> None:
        self.put(STRATEGY, strategy(ROW))
        base = self.commit()
        (self.root / STRATEGY).unlink()
        self.commit()
        config = yaml.safe_load((self.root / CONFIG).read_text())
        found = [s for s in verify.plan(self.root, config, base)[0] if s.name == "K27 tests"]
        self.assertEqual(len(found), 1)
        self.assertIn(f"check-tests --base {base}", found[0].command)

    def test_a_change_that_renames_the_strategy_away_gets_the_step(self) -> None:
        self.put(STRATEGY, strategy(ROW))
        base = self.commit()
        self.git("mv", STRATEGY, "docs/old-strategy.md")
        self.commit()
        config = yaml.safe_load((self.root / CONFIG).read_text())
        found = [s for s in verify.plan(self.root, config, base)[0] if s.name == "K27 tests"]
        self.assertEqual(len(found), 1)
        self.assertIn(f"check-tests --base {base}", found[0].command)


class RenderStepTests(Repo):
    def workflow_steps(self, version: str, extra: str = "") -> list[dict]:
        self.config(extra, version)
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            render.render(self.root, FRAMEWORK)
        data = yaml.safe_load((self.root / WORKFLOW).read_text(encoding="utf-8"))
        return data["jobs"]["checks"]["steps"]

    def test_the_step_runs_the_check_from_1_14_0(self) -> None:
        found = [s for s in self.workflow_steps("1.14.0") if s.get("name") == STEP]
        self.assertEqual(len(found), 1)
        self.assertIn('check-tests --base "origin/${BASE_REF}" --format github', found[0]["run"])
        self.assertEqual(found[0]["env"]["BASE_REF"], "${{ github.base_ref }}")

    def test_an_older_version_or_none_has_no_step(self) -> None:
        for version, extra in (("1.13.0", ""), ("1.14.0", "testing: none\n")):
            with self.subTest(version=version, extra=extra):
                self.assertNotIn(STEP, [s.get("name") for s in self.workflow_steps(version, extra)])


if __name__ == "__main__":
    unittest.main()
