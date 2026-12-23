"""Tests for the oracle guard: `stone check-oracles --base REF` fails a branch that weakens an existing
oracle with no recorded yes of a person."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from stone import cli, oracle_guard

ORACLE = "tests/oracles/price.py"
CONFIG = ".cornerstone/config.yaml"


class OracleGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q", "-b", "dev")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        self.write(ORACLE, "def model(case):\n    return case * 2\n")
        self.write("src/price.py", "x = 1\n")
        self.commit("feat: base")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=True)

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def base_config(self, text: str) -> None:
        self.write(CONFIG, text)
        self.commit("chore: config")

    def branch(self) -> None:
        self.git("checkout", "-q", "-b", "work")

    def failures(self, base: str = "dev") -> list[str]:
        return [line.text for line in oracle_guard.run(self.root, base) if line.failed]

    def test_a_change_of_other_files_passes(self) -> None:
        self.branch()
        self.write("src/price.py", "x = 2\n")
        self.commit("feat: price")
        self.assertEqual(self.failures(), [])

    def test_a_new_oracle_passes(self) -> None:
        self.branch()
        self.write("tests/oracles/tax.py", "x = 1\n")
        self.commit("test: tax oracle")
        self.assertEqual(self.failures(), [])

    def test_an_edit_a_delete_and_a_move_fail(self) -> None:
        for name, change in (("edit", lambda: self.write(ORACLE, "def model(case):\n    return None\n")),
                             ("delete", lambda: (self.root / ORACLE).unlink()),
                             ("move", lambda: self.git("mv", ORACLE, "src/old_oracle.py")),
                             ("move inside", lambda: self.git("mv", ORACLE, "tests/oracles/_price.py"))):
            with self.subTest(name):
                self.git("checkout", "-q", "-B", "work", "dev")
                change()
                self.commit("test: change the oracle")
                found = self.failures()
                self.assertEqual(len(found), 1)
                self.assertIn(ORACLE, found[0])

    def test_a_trailer_with_words_passes_only_the_path_it_names(self) -> None:
        self.write("tests/oracles/tax.py", "x = 1\n")
        self.commit("test: tax oracle")
        self.branch()
        self.write(ORACLE, "x = 3\n")
        self.write("tests/oracles/tax.py", "x = 3\n")
        self.commit(f'test: new rule\n\nThe rule changed.\n\nRole: tester\nOracle-change: {ORACLE} "Drop it", 2026-12-23')
        found = self.failures()
        self.assertEqual(len(found), 1)
        self.assertIn("tests/oracles/tax.py", found[0])

    def test_a_trailer_with_no_words_does_not_pass(self) -> None:
        self.branch()
        self.write(ORACLE, "x = 3\n")
        self.commit(f"test: new rule\n\nOracle-change: {ORACLE}\nRole: tester")
        self.assertEqual(len(self.failures()), 1)

    def test_a_yes_on_the_base_does_not_count_for_the_branch(self) -> None:
        self.write(ORACLE, "x = 2\n")
        self.commit(f"test: old change\n\nOracle-change: {ORACLE} yes")
        self.branch()
        self.write(ORACLE, "x = 3\n")
        self.commit("test: second change")
        self.assertEqual(len(self.failures()), 1)

    def test_a_change_that_only_the_base_has_does_not_fail_the_branch(self) -> None:
        self.branch()
        self.commit("chore: empty")
        self.git("checkout", "-q", "dev")
        self.write(ORACLE, "x = 9\n")
        self.commit("test: on dev")
        self.git("checkout", "-q", "work")
        self.assertEqual(self.failures(), [])

    def test_a_dropped_folder_and_an_edit_in_it_both_fail(self) -> None:
        for value in ("none", "[other/]"):
            with self.subTest(value):
                self.git("checkout", "-q", "-B", "work", "dev")
                self.write(CONFIG, f"oracles: {value}\n")
                self.write(ORACLE, "x = 3\n")
                self.commit("chore: config")
                found = self.failures()
                self.assertEqual(len(found), 2)
                self.assertIn("tests/oracles/ is no longer", found[0])
                self.assertIn(ORACLE, found[1])

    def test_the_folders_come_from_the_config_of_the_base(self) -> None:
        self.write("checks/model.py", "x = 1\n")
        self.base_config("oracles: [./checks]\n")
        self.branch()
        self.write("checks/model.py", "x = 2\n")
        self.write(ORACLE, "x = 2\n")  # not an oracle folder in this repo
        self.commit("test: change")
        found = self.failures()
        self.assertEqual(len(found), 1)
        self.assertIn("checks/model.py", found[0])

    def test_oracles_none_on_the_base_has_nothing_to_guard(self) -> None:
        self.base_config("oracles: none\n")
        self.branch()
        self.write(ORACLE, "x = 3\n")
        self.commit("test: change")
        self.assertEqual(self.failures(), [])

    def test_a_dropped_folder_with_no_file_passes(self) -> None:
        self.base_config("oracles: [tests/oracles/, empty/]\n")
        self.branch()
        self.write(CONFIG, "oracles: [tests/oracles/]\n")
        self.commit("chore: config")
        self.assertEqual(self.failures(), [])

    def test_a_missing_base_or_a_bad_config_fails(self) -> None:
        self.assertEqual(len(self.failures("origin/nope")), 1)
        self.base_config("oracles: 5\n")
        self.assertEqual(len(self.failures()), 1)

    def test_an_edit_that_is_not_committed_fails(self) -> None:
        self.branch()
        self.write(ORACLE, "x = 3\n")
        self.assertEqual(len(self.failures()), 1)

    def test_a_linked_config_that_turns_the_oracles_off_fails(self) -> None:
        self.branch()
        self.write("real.yaml", "oracles: none\n")
        (self.root / ".cornerstone").mkdir()
        (self.root / CONFIG).symlink_to("../real.yaml")
        self.commit("chore: link")
        self.assertEqual(len(self.failures()), 1)

    def test_a_path_with_a_space_and_a_key_in_lower_case_can_get_a_yes(self) -> None:
        self.write("tests/oracles/my price.py", "x = 1\n")
        self.commit("test: base")
        self.branch()
        self.write("tests/oracles/my price.py", "x = 2\n")
        self.commit("test: change\n\noracle-change: tests/oracles/my price.py yes, drop it")
        self.assertEqual(self.failures(), [])

    def test_another_form_of_the_same_folder_passes(self) -> None:
        self.branch()
        self.write(CONFIG, "oracles: [./tests//oracles]\n")
        self.commit("chore: config")
        self.assertEqual(self.failures(), [])

    def test_the_merge_commit_of_a_pr_sees_the_change_and_the_yes(self) -> None:
        self.branch()
        self.write(ORACLE, "x = 3\n")
        self.commit("test: change")
        self.git("checkout", "-q", "dev")
        self.write("src/price.py", "x = 5\n")
        self.commit("feat: other")
        self.git("checkout", "-q", "--detach")
        self.git("merge", "-q", "--no-edit", "work")
        self.assertEqual(len(self.failures()), 1)
        self.git("checkout", "-q", "work")
        self.commit(f"test: yes\n\nOracle-change: {ORACLE} yes")
        self.git("checkout", "-q", "--detach", "dev")
        self.git("merge", "-q", "--no-edit", "work")
        self.assertEqual(self.failures(), [])

    def test_a_changed_oracle_that_exits_does_not_end_the_command_with_0(self) -> None:
        self.branch()
        self.write(ORACLE, "raise SystemExit(0)\n")
        self.commit("test: exit")
        for args in ((), ("--base", "dev")):
            with self.subTest(args), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["check-oracles", "--root", str(self.root), *args]), 1)

    def test_the_command_fails_only_with_the_base(self) -> None:
        self.write(ORACLE, "x = 3\n")  # not a full oracle, so the runner reports 1 failure of its own
        self.base_config("oracles: none\n")
        self.git("checkout", "-q", "HEAD~1")
        self.git("checkout", "-q", "-b", "work")
        self.write(CONFIG, "oracles: none\n")
        self.commit("chore: turn the oracles off")
        for args, code in (((), 0), (("--base", "HEAD~1"), 1)):
            with self.subTest(args), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(["check-oracles", "--root", str(self.root), *args]), code)
            self.assertEqual("oracle guard: FAIL" in out.getvalue(), bool(code))


if __name__ == "__main__":
    unittest.main()
