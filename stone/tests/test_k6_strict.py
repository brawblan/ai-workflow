"""Tests for `approvals.enforce: strict` in K6 and the CODEOWNERS check (D138, customization.md).
Each test renders into a temp git repo with the real framework folder, commits with trailers,
and runs the generated `.cornerstone/checks/protected_paths.py`."""

from __future__ import annotations

import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stone import approvals, framework_check
from test_approvals import ROLE_NAMES
from test_coordinator_rules import CONFIG, CoordinatorRulesCase

K6 = ".cornerstone/checks/protected_paths.py"
STRICT = "approvals:\n  enforce: strict\n"
TRAILER = "Co-Authored-By: Someone <someone@example.com>"


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True)


class K6Case(CoordinatorRulesCase):
    def setUp(self) -> None:
        super().setUp()
        self.n = 0

    def start(self, extra: str = "") -> None:
        self.configure("1.11.0", extra=extra)
        self.render()
        run(self.root, "git", "init", "-q", "-b", "main")
        run(self.root, "git", "config", "user.email", "t@example.com")
        run(self.root, "git", "config", "user.name", "T")
        run(self.root, "git", "config", "commit.gpgsign", "false")
        run(self.root, "git", "add", "-A")
        run(self.root, "git", "commit", "-q", "-m", "base")
        run(self.root, "git", "tag", "base")

    def commit(self, path: str, role: str | None = None, actor: str | None = None) -> None:
        self.n += 1
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"change {self.n}\n", encoding="utf-8")
        trailers = [f"Role: {role}"] if role else []
        trailers += [f"Actor: {actor}"] if actor else []
        message = "change\n\n" + "\n".join(trailers + [TRAILER])
        run(self.root, "git", "add", "-A")
        done = run(self.root, "git", "commit", "-q", "-m", message)
        self.assertEqual(done.returncode, 0, done.stderr)

    def k6(self) -> subprocess.CompletedProcess:
        return run(self.root, sys.executable, K6, "base")

    def passes(self) -> None:
        done = self.k6()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def fails(self, *words: str) -> None:
        done = self.k6()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        for word in words:
            self.assertIn(word, done.stdout)


TEST_FILE = "spec-tests/a.py"
CHECK_FILE = "ci-checks/a.py"
HARNESS_FILE = ".cornerstone/extra.txt"
SOURCE_FILE = "src/app.py"


class LooseTest(K6Case):
    def test_tester_may_change_a_check(self) -> None:
        self.start()
        self.commit(CHECK_FILE, "tester")
        self.passes()

    def test_implementer_changing_a_test_fails(self) -> None:
        self.start()
        self.commit(TEST_FILE, "implementer")
        self.fails("spec-tests/a.py")

    def test_explicit_loose_matches_default(self) -> None:
        self.start("approvals:\n  enforce: loose\n")
        self.commit(CHECK_FILE, "tester")
        self.passes()


class StrictTest(K6Case):
    def setUp(self) -> None:
        super().setUp()
        self.start(STRICT)

    def test_tester_changing_a_check_fails(self) -> None:
        self.commit(CHECK_FILE, "tester")
        self.fails("ci-checks/a.py")

    def test_tester_changing_a_test_passes(self) -> None:
        self.commit(TEST_FILE, "tester")
        self.passes()

    def test_maintainer_agent_changing_a_check_passes(self) -> None:
        self.commit(CHECK_FILE, "maintainer", "agent")
        self.passes()

    def test_maintainer_changing_a_test_fails(self) -> None:
        self.commit(TEST_FILE, "maintainer", "agent")
        self.fails("spec-tests/a.py")

    def test_human_human_changes_anything(self) -> None:
        for path in (TEST_FILE, CHECK_FILE, HARNESS_FILE):
            self.commit(path, "human", "human")
        self.passes()

    def test_human_with_agent_actor_fails_with_actor_message(self) -> None:
        self.commit(CHECK_FILE, "human", "agent")
        self.fails("needs Actor: human")

    def test_human_without_actor_fails(self) -> None:
        self.commit(CHECK_FILE, "human")
        self.fails("needs Actor: human")

    def test_unknown_role_fails(self) -> None:
        self.commit(CHECK_FILE, "wizard")
        self.fails("Role: wizard")

    def test_no_trailer_counts_as_implementer(self) -> None:
        self.commit(CHECK_FILE)
        self.fails("Role: implementer")

    def test_implementer_changing_source_passes(self) -> None:
        self.commit(SOURCE_FILE, "implementer")
        self.passes()

    def test_unknown_role_changing_source_passes(self) -> None:
        self.commit(SOURCE_FILE, "wizard")
        self.passes()


class StrictNarrowedMaintainerTest(K6Case):
    def test_maintainer_limited_to_checks_cannot_change_cornerstone(self) -> None:
        self.start(STRICT + "roles:\n  maintainer:\n    actor: any\n    may_change: [checks]\n")
        self.commit(HARNESS_FILE, "maintainer", "agent")
        self.fails(".cornerstone/extra.txt")

    def test_maintainer_limited_to_checks_can_change_a_check(self) -> None:
        self.start(STRICT + "roles:\n  maintainer:\n    actor: any\n    may_change: [checks]\n")
        self.commit(CHECK_FILE, "maintainer", "agent")
        self.passes()

    def test_default_maintainer_may_change_cornerstone(self) -> None:
        self.start(STRICT)
        self.commit(HARNESS_FILE, "maintainer", "agent")
        self.passes()

    def test_role_with_actor_agent_needs_agent_trailer(self) -> None:
        self.start(STRICT + "roles:\n  maintainer:\n    actor: agent\n    may_change: [checks]\n")
        self.commit(CHECK_FILE, "maintainer", "human")
        self.fails("needs Actor: agent")


class StrictKeysAndNotesTest(K6Case):
    def test_upper_case_role_key_follows_a_lower_case_trailer(self) -> None:
        self.start(STRICT + "roles:\n  Tester:\n    actor: any\n    may_change: [checks]\n")
        self.commit(CHECK_FILE, "tester")
        self.passes()

    def test_human_note_with_actor_note_passes(self) -> None:
        self.start(STRICT + "commits:\n  trailers: notes\n")
        self.commit(CHECK_FILE)
        note = "Role: human\nActor: human\n"
        run(self.root, "git", "notes", "--ref=refs/notes/cornerstone", "add", "-m", note, "HEAD")
        self.passes()

    def test_human_note_without_actor_note_fails(self) -> None:
        self.start(STRICT + "commits:\n  trailers: notes\n")
        self.commit(CHECK_FILE)
        run(self.root, "git", "notes", "--ref=refs/notes/cornerstone", "add", "-m", "Role: human", "HEAD")
        self.fails("needs Actor: human")


class RenderedConstantsTest(K6Case):
    def constants(self) -> dict:
        tree = ast.parse((self.root / K6).read_text(encoding="utf-8"))
        found = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("ROLE_PATHS", "ROLE_ACTORS"):
                found[node.targets[0].id] = ast.literal_eval(node.value)
        return found

    def test_loose_writes_no_constants_and_no_strict_text(self) -> None:
        self.configure("1.11.0")
        self.render()
        self.assertEqual(self.constants(), {})
        self.assertNotIn("strict", (self.root / K6).read_text(encoding="utf-8"))

    def test_strict_writes_a_dict_with_all_roles(self) -> None:
        self.configure("1.11.0", extra=STRICT)
        self.render()
        found = self.constants()
        self.assertIsInstance(found["ROLE_PATHS"], dict)
        self.assertEqual(sorted(found["ROLE_PATHS"]), sorted(ROLE_NAMES))
        self.assertEqual(found["ROLE_ACTORS"], {"human": "human"})

    def test_strict_implementer_has_no_protected_path(self) -> None:
        self.configure("1.11.0", extra=STRICT)
        self.render()
        self.assertEqual(self.constants()["ROLE_PATHS"]["implementer"], [])

    def test_strict_tester_has_the_test_folder_only(self) -> None:
        self.configure("1.11.0", extra=STRICT)
        self.render()
        self.assertEqual(self.constants()["ROLE_PATHS"]["tester"], ["spec-tests/"])


class EnforceValueTest(CoordinatorRulesCase):
    def test_bogus_is_a_problem(self) -> None:
        self.assertTrue(approvals.problems({"approvals": {"enforce": "bogus"}}))

    def test_loose_and_strict_are_not_problems(self) -> None:
        for value in ("loose", "strict"):
            self.assertEqual(approvals.problems({"approvals": {"enforce": value}}), [])

    def test_stone_check_rejects_bogus(self) -> None:
        self.configure("1.11.0", extra="approvals:\n  enforce: bogus\n")
        findings = framework_check.check_config(self.root, FRAMEWORK_PATH)
        self.assertTrue(any("enforce" in str(item) for item in findings), findings)


from test_coordinator_rules import FRAMEWORK as FRAMEWORK_PATH  # noqa: E402

AGENT = {"approvals": {"protected_paths": {"approver": "agent"}},
         "paths": {"tests": ["spec-tests/"], "checks": ["ci-checks/"]}}
HUMAN = {"paths": AGENT["paths"]}
FULL = "spec-tests/ @owner\nci-checks/ @owner\n/.cornerstone/ @owner\n"


class CodeownersTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, text: str, name: str = ".github/CODEOWNERS") -> None:
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def test_agent_without_file_is_a_problem(self) -> None:
        self.assertTrue(approvals.codeowners_problems(self.root, AGENT))

    def test_full_file_has_no_problem(self) -> None:
        self.write(FULL)
        self.assertEqual(approvals.codeowners_problems(self.root, AGENT), [])

    def test_other_locations_count(self) -> None:
        for name in ("CODEOWNERS", "docs/CODEOWNERS"):
            with self.subTest(name=name):
                self.write(FULL, name)
                self.assertEqual(approvals.codeowners_problems(self.root, AGENT), [])
                (self.root / name).unlink()

    def test_missing_checks_rule_is_named(self) -> None:
        self.write("spec-tests/ @owner\n/.cornerstone/ @owner\n")
        found = approvals.codeowners_problems(self.root, AGENT)
        self.assertEqual(len(found), 1)
        self.assertIn("ci-checks/", found[0])

    def test_missing_cornerstone_rule_is_named(self) -> None:
        self.write("spec-tests/ @owner\nci-checks/ @owner\n# .cornerstone/ @owner\n")
        found = approvals.codeowners_problems(self.root, AGENT)
        self.assertEqual(len(found), 1)
        self.assertIn(".cornerstone/", found[0])

    def test_glob_rule_counts(self) -> None:
        self.write("/spec-tests/** @owner\nci-checks/ @owner\n/.cornerstone/ @owner\n")
        self.assertEqual(approvals.codeowners_problems(self.root, AGENT), [])

    def test_pattern_without_owner_does_not_count(self) -> None:
        self.write("spec-tests/\nci-checks/ @owner\n/.cornerstone/ @owner\n")
        found = approvals.codeowners_problems(self.root, AGENT)
        self.assertEqual(len(found), 1)
        self.assertIn("spec-tests/", found[0])

    def test_human_approver_needs_no_file(self) -> None:
        self.assertEqual(approvals.codeowners_problems(self.root, HUMAN), [])
        self.assertEqual(approvals.codeowners_problems(self.root, {}), [])


if __name__ == "__main__":
    unittest.main()
