"""Tests for check K27, "required tests": `stone check-tests` and the `testing` key. Each test builds a temp git repo."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from stone import cli

CONFIG = ".cornerstone/config.yaml"
STRATEGY = "docs/testing-strategy.md"
BASE = "framework_version: 2.0.0\ncheck: make check\npaths: {tests: [tests/]}\n"
ROW = ("export.R1", "A user can export", "unit")


def strategy(*rows: tuple[str, str, str], approved: str | None = "2026-12-01", tail: str = "") -> str:
    """Return the text of a strategy file. approved=None leaves the key out."""
    front = "owner: octocat\n" + ("" if approved is None else f"approved: {approved}\n")
    table = "".join(f"| {' | '.join(row)} |\n" for row in rows)
    return (f"---\n{front}---\n\n# Testing strategy\n\n## Required behavior\n\n"
            f"| ID | Behavior | Test type |\n| --- | --- | --- |\n{table}\n{tail}")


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

    def config(self, extra: str = "") -> None:
        self.put(CONFIG, BASE + extra)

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


class RemovedApprovalTests(Repo):
    def test_a_bad_base_ref_cannot_run(self) -> None:
        self.commit()
        code, out = self.run_check("--base", "no-such-ref")
        self.assertEqual(code, 2, out)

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

    def test_each_form_of_a_test_path_finds_the_test(self) -> None:
        self.put(STRATEGY, strategy(ROW))
        for form, path in (("tests", "tests/deep/test_a.py"), ("**/*.test.ts", "src/a/export.test.ts"),
                           ("**/*.test.ts", "export.test.ts"), ("e2e/*.ts", "e2e/export.ts")):
            with self.subTest(form=form, path=path):
                self.put(CONFIG, BASE.replace("[tests/]", f'["{form}"]'))
                self.put(path, "export_r1\n")
                self.assert_passes(self.check())
                (self.root / path).unlink()
                self.put(f"other/{Path(path).stem}.txt", "export_r1\n")
                self.assert_finding(self.check(), "export.R1")

    def test_no_test_path_cannot_run(self) -> None:
        self.put(CONFIG, "framework_version: 2.0.0\ncheck: make check\n")
        self.put(STRATEGY, strategy(ROW))
        code, out = self.check()
        self.assertEqual(code, 2, out)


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


if __name__ == "__main__":
    unittest.main()
