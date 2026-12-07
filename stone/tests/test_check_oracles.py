"""Tests for `stone check-oracles` (D126, docs/plans/oracles.md, step 2).

Each test builds a temp repo with `.cornerstone/config.yaml` (`oracles: [oracles]`), a target module
on `sys.path`, and one or more oracle files. Run them with the source tree on the path:
`PYTHONPATH=stone/src python -m unittest stone/tests/test_check_oracles.py`.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import itertools
import sys
import tempfile
import unittest
from pathlib import Path

from stone import cli, oracles_check

TARGET = """\
def double(x):
    return x * 2


def strict(x):
    if x < 0:
        raise ValueError("negative")
    return x
"""

GENERATE = "def generate(rng):\n    return rng.randint(-5, 5)\n"
MODEL = "def model(case):\n    return case * 2\n"
WRONG_MODEL = "def model(case):\n    return case * 2 + 1\n"

_counter = itertools.count()


class OracleCase(unittest.TestCase):
    """A temp repo, a target module on sys.path, and helpers to write oracle files."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.mod = f"oracle_target_{next(_counter)}"
        (self.root / "src").mkdir()
        (self.root / "src" / f"{self.mod}.py").write_text(TARGET, encoding="utf-8")
        sys.path.insert(0, str(self.root / "src"))
        self.addCleanup(self._unload)
        self.config("oracles: [oracles]\n")
        (self.root / "oracles").mkdir()

    def _unload(self) -> None:
        sys.path.remove(str(self.root / "src"))
        for name in [n for n in sys.modules
                     if n == self.mod or n.startswith("_stone_oracle_")]:
            del sys.modules[name]

    def config(self, text: str) -> None:
        (self.root / ".cornerstone").mkdir(exist_ok=True)
        (self.root / ".cornerstone" / "config.yaml").write_text(text, encoding="utf-8")

    def write(self, name: str, source: str, folder: str = "oracles") -> Path:
        path = self.root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def oracle(self, name: str = "double.py", *, generate: str | None = GENERATE,
               model: str | None = MODEL, code: str | None = None,
               faults: str | None = "default", extra: str = "") -> Path:
        """Write an oracle file. A part set to None is left out. By default, code_under_test calls
        the target through the module, so that a patch reaches it."""
        if code is None:
            code = f"def code_under_test(case):\n    return {self.mod}.double(case)\n"
        if faults == "default":
            faults = f"FAULTS = {{'off_by_one': ('{self.mod}.double', lambda x: x * 2 + 1)}}\n"
        parts = [f"import {self.mod}\n", generate, model, code, faults, extra]
        return self.write(name, "\n".join(part for part in parts if part))

    def run_check(self, count: int = 50) -> list[oracles_check.Line]:
        return oracles_check.run(self.root, count)

    @staticmethod
    def text(lines: list[oracles_check.Line]) -> str:
        return "\n".join(line.text for line in lines)

    @staticmethod
    def failures(lines: list[oracles_check.Line]) -> list[oracles_check.Line]:
        return [line for line in lines if line.failed]

    def assert_fails(self, lines: list[oracles_check.Line], *needles: str) -> None:
        self.assertTrue(self.failures(lines), self.text(lines))
        for needle in needles:
            self.assertIn(needle, self.text(lines))


class ConfigTests(OracleCase):
    def test_no_config_file_gives_one_notice(self) -> None:
        (self.root / ".cornerstone" / "config.yaml").unlink()
        lines = self.run_check()
        self.assertEqual(len(lines), 1, self.text(lines))
        self.assertFalse(lines[0].failed)
        self.assertIn("notice", lines[0].text)

    def test_no_oracles_key_gives_one_notice(self) -> None:
        self.config("profile: standard\n")
        lines = self.run_check()
        self.assertEqual(len(lines), 1, self.text(lines))
        self.assertFalse(lines[0].failed)
        self.assertIn("notice", lines[0].text)

    def test_no_key_and_no_default_folder_gives_a_notice(self) -> None:
        self.config("profile: standard\n")
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("no tests/oracles/ folder", self.text(lines))

    def test_no_key_runs_the_oracles_of_the_default_folder(self) -> None:
        self.config("profile: standard\n")
        folder = self.root / "tests" / "oracles"
        folder.mkdir(parents=True)
        (folder / "double.py").write_text(
            f"import {self.mod}\n{GENERATE}{MODEL}"
            f"def code_under_test(case):\n    return {self.mod}.double(case)\n"
            "FAULTS = {'off-by-one': ('" + self.mod + ".double', lambda x: x * 2 + 1)}\n",
            encoding="utf-8")
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("caught", self.text(lines))

    def test_none_turns_the_check_off_with_a_notice(self) -> None:
        self.config("oracles: none\n")
        lines = self.run_check()
        self.assertEqual(len(lines), 1, self.text(lines))
        self.assertFalse(lines[0].failed)
        self.assertIn("is none", lines[0].text)

    def test_oracles_not_a_list_fails(self) -> None:
        for value in ("oracles: oracles\n", "oracles: {a: b}\n", "oracles: [1, 2]\n"):
            with self.subTest(value=value):
                self.config(value)
                self.assert_fails(self.run_check(), "must be none, or a list of folders")

    def test_missing_folder_fails(self) -> None:
        self.config("oracles: [oracles, nowhere]\n")
        self.assert_fails(self.run_check(), "no such folder")

    def test_empty_folder_gives_notice(self) -> None:
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("no oracle file", self.text(lines))

    def test_only_underscore_files_give_notice(self) -> None:
        self.write("_helpers.py", "raise RuntimeError('must not be imported')\n")
        self.write("__init__.py", "")
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("notice", self.text(lines))
        self.assertIn("no oracle file", self.text(lines))

    def test_relative_folder_is_read_from_the_root(self) -> None:
        self.config("oracles: [tests/oracles/]\n")
        self.oracle("double.py")
        (self.root / "tests" / "oracles").mkdir(parents=True)
        (self.root / "oracles" / "double.py").rename(self.root / "tests" / "oracles" / "double.py")
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("pass", lines[0].text)


class RunTests(OracleCase):
    def test_passing_oracle_catches_its_fault(self) -> None:
        self.oracle()
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("pass", lines[0].text)
        self.assertTrue(any("caught" in line.text for line in lines), self.text(lines))

    def test_fault_is_restored_after_the_check(self) -> None:
        self.oracle()
        self.run_check()
        self.assertEqual(importlib.import_module(self.mod).double(3), 6)

    def test_missed_fault_fails(self) -> None:
        self.oracle(faults=f"FAULTS = {{'same': ('{self.mod}.double', {self.mod}.double)}}\n")
        self.assert_fails(self.run_check(), "missed the fault")

    def test_one_missed_fault_among_caught_ones_fails(self) -> None:
        self.oracle(faults=f"FAULTS = {{'caught': ('{self.mod}.double', lambda x: x), "
                           f"'same': ('{self.mod}.double', {self.mod}.double)}}\n")
        lines = self.run_check()
        self.assertEqual(len(self.failures(lines)), 1, self.text(lines))
        self.assert_fails(lines, "missed the fault", "caught")

    def test_code_that_disagrees_with_the_model_fails_and_skips_faults(self) -> None:
        self.oracle(model=WRONG_MODEL)
        lines = self.run_check()
        self.assert_fails(lines, "the code gave")
        fault_lines = [line for line in lines if line.text.startswith("fault ")]
        self.assertTrue(fault_lines, self.text(lines))
        for line in fault_lines:
            self.assertIn("skipped", line.text)
            self.assertFalse(line.failed)

    def test_no_faults_fails(self) -> None:
        self.oracle(faults=None)
        self.assert_fails(self.run_check(), "FAULTS")

    def test_empty_faults_fails(self) -> None:
        self.oracle(faults="FAULTS = {}\n")
        self.assert_fails(self.run_check(), "FAULTS")

    def test_fault_that_is_not_a_tuple_fails(self) -> None:
        for faults in (f"FAULTS = {{'bad': '{self.mod}.double'}}\n",
                       f"FAULTS = {{'bad': ['{self.mod}.double', None]}}\n",
                       f"FAULTS = {{'bad': ('{self.mod}.double',)}}\n",
                       f"FAULTS = {{'bad': ('{self.mod}.double', None, None)}}\n",
                       "FAULTS = {'bad': (None, None)}\n",
                       "FAULTS = ['bad']\n"):
            with self.subTest(faults=faults):
                self.oracle(faults=faults)
                self.assert_fails(self.run_check(), "FAIL")

    def test_missing_functions_are_named(self) -> None:
        cases = {"generate": dict(generate=None),
                 "model": dict(model=None),
                 "code_under_test": dict(code="x = 1\n")}
        for name, kwargs in cases.items():
            with self.subTest(missing=name):
                self.oracle(**kwargs)
                lines = self.run_check()
                self.assert_fails(lines, f"no function {name}")

    def test_all_missing_functions_are_named_together(self) -> None:
        self.oracle(generate=None, model=None, code="x = 1\n")
        self.assert_fails(self.run_check(), "generate", "model", "code_under_test")

    def test_import_error_in_the_oracle_file_fails(self) -> None:
        self.write("broken.py", "import module_that_does_not_exist_anywhere\n")
        self.assert_fails(self.run_check(), "broken.py", "import")

    def test_syntax_error_in_the_oracle_file_fails(self) -> None:
        self.write("broken.py", "def (:\n")
        self.assert_fails(self.run_check(), "broken.py")

    def test_error_in_generate_fails(self) -> None:
        self.oracle(generate="def generate(rng):\n    raise RuntimeError('boom')\n")
        self.assert_fails(self.run_check(), "generate()", "boom")

    def test_unpatchable_attribute_fails(self) -> None:
        self.oracle(faults=f"FAULTS = {{'gone': ('{self.mod}.no_such_name', None)}}\n")
        self.assert_fails(self.run_check(), "cannot patch")

    def test_unpatchable_module_fails(self) -> None:
        self.oracle(faults="FAULTS = {'gone': ('no_such_module_anywhere.double', None)}\n")
        self.assert_fails(self.run_check(), "cannot patch")

    def _strict_oracle(self, raised: str) -> None:
        model = (f"def model(case):\n    if case < 0:\n        raise {raised}('other text')\n"
                 "    return case\n")
        code = f"def code_under_test(case):\n    return {self.mod}.strict(case)\n"
        faults = f"FAULTS = {{'no_raise': ('{self.mod}.strict', lambda x: x)}}\n"
        self.oracle(model=model, code=code, faults=faults)

    def test_same_exception_type_passes(self) -> None:
        # The code and the model raise ValueError with different text: the types match.
        self._strict_oracle("ValueError")
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertTrue(any("caught" in line.text for line in lines), self.text(lines))

    def test_different_exception_type_fails(self) -> None:
        self._strict_oracle("KeyError")
        self.assert_fails(self.run_check(), "the code gave")

    def test_seed_is_shown(self) -> None:
        self.oracle(extra="SEED = 4242\n")
        lines = self.run_check()
        self.assertFalse(self.failures(lines), self.text(lines))
        self.assertIn("seed 4242", lines[0].text)

    def test_default_seed_is_shown(self) -> None:
        self.oracle()
        self.assertIn(f"seed {oracles_check.DEFAULT_SEED}", self.run_check()[0].text)

    def test_the_seed_fixes_the_cases(self) -> None:
        record = self.root / "record.txt"
        generate = ("def generate(rng):\n    value = rng.randint(0, 10 ** 9)\n"
                    f"    with open({str(record)!r}, 'a') as handle:\n"
                    "        handle.write(str(value) + chr(10))\n"
                    "    return value\n")
        self.oracle(generate=generate, extra="SEED = 7\n")
        self.run_check(count=5)
        first = record.read_text(encoding="utf-8")
        record.unlink()
        self.run_check(count=5)
        self.assertEqual(first, record.read_text(encoding="utf-8"))

    def test_case_count_is_used(self) -> None:
        self.oracle()
        self.assertIn("7 cases", self.run_check(count=7)[0].text)

    def test_each_oracle_file_is_checked(self) -> None:
        self.oracle("a.py")
        self.oracle("b.py", model="def model(case):\n    return case * 3\n")
        lines = self.run_check()
        text = self.text(lines)
        self.assertTrue(any(line.failed and "b.py" in line.text for line in lines), text)
        self.assertFalse(any(line.failed and "a.py" in line.text for line in lines), text)
        self.assertIn("a.py", text)


class CliTests(OracleCase):
    def invoke(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["check-oracles", "--root", str(self.root), *args])
        return code, out.getvalue()

    def test_pass_exits_0(self) -> None:
        self.oracle()
        code, output = self.invoke()
        self.assertEqual(code, 0, output)
        self.assertIn("0 failure(s)", output)

    def test_failure_exits_1(self) -> None:
        self.oracle(model=WRONG_MODEL)
        code, output = self.invoke()
        self.assertEqual(code, 1, output)
        self.assertIn("the code gave", output)

    def test_no_config_exits_0(self) -> None:
        (self.root / ".cornerstone" / "config.yaml").unlink()
        code, output = self.invoke()
        self.assertEqual(code, 0, output)

    def test_cases_option_is_used(self) -> None:
        self.oracle()
        code, output = self.invoke("--cases", "3")
        self.assertEqual(code, 0, output)
        self.assertIn("3 cases", output)

    def test_zero_cases_is_refused(self) -> None:
        # The plan says exit 1. cli.py returns 2 (a usage error). The owner chose the code: 2.
        self.oracle()
        code, output = self.invoke("--cases", "0")
        self.assertEqual(code, 2, output)
        self.assertIn("--cases must be 1 or more", output)


if __name__ == "__main__":
    unittest.main()
