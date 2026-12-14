"""Tests for K6 when the trailers are split into more than one paragraph.
git reads only the last paragraph as trailers. K6 falls back to the trailer-like lines at the
end of the message, skips blank lines, and prints a notice."""

from __future__ import annotations

import unittest

import test_k6_strict as base

NOTICE = "K6: notice:"
PROTECTED_FILE = base.HARNESS_FILE  # a protected path in the fixture config
CO = "Co-Authored-By: A <a@b>"


class SplitTrailerTest(base.K6Case):
    def commit_message(self, path: str, message: str) -> None:
        self.n += 1
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"change {self.n}\n", encoding="utf-8")
        base.run(self.root, "git", "add", "-A")
        done = base.run(self.root, "git", "commit", "-q", "-m", message)
        self.assertEqual(done.returncode, 0, done.stderr)

    def split(self, role: str) -> str:
        return f"subject\n\nbody line\n\nRole: {role}\n\nActor: agent\n\n{CO}"

    def test_split_human_passes_with_notice(self) -> None:
        self.start()
        self.commit_message(PROTECTED_FILE, self.split("human"))
        done = self.k6()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(NOTICE, done.stdout)
        self.assertIn("more than one paragraph", done.stdout)
        self.assertIn("0 finding(s)", done.stdout)

    def test_split_implementer_fails_with_notice(self) -> None:
        self.start()
        self.commit_message(PROTECTED_FILE, self.split("implementer"))
        self.fails(PROTECTED_FILE, NOTICE)

    def test_contiguous_block_has_no_notice(self) -> None:
        self.start()
        self.commit_message(PROTECTED_FILE, f"subject\n\nbody line\n\nRole: human\nActor: agent\n{CO}")
        done = self.k6()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn(NOTICE, done.stdout)

    def test_prose_last_paragraph_stops_the_fallback(self) -> None:
        self.start()
        self.commit_message(PROTECTED_FILE, "subject\n\nRole: human\n\nThis is a normal sentence.")
        self.fails(PROTECTED_FILE)
        self.assertNotIn(NOTICE, self.k6().stdout)

    def test_split_tester_changing_a_test_passes(self) -> None:
        self.start()
        self.commit_message(base.TEST_FILE, self.split("tester"))
        done = self.k6()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(NOTICE, done.stdout)

    def test_last_role_in_a_split_block_wins(self) -> None:
        self.start()
        self.commit_message(PROTECTED_FILE, f"subject\n\nRole: implementer\n\nRole: human\n\n{CO}")
        done = self.k6()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(NOTICE, done.stdout)

    def test_last_role_implementer_after_human_fails(self) -> None:
        self.start()
        self.commit_message(PROTECTED_FILE, f"subject\n\nRole: human\n\nRole: implementer\n\n{CO}")
        self.fails(PROTECTED_FILE)


if __name__ == "__main__":
    unittest.main()
