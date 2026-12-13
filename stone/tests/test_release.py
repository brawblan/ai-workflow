"""Tests for `stone release` (D143): `prep` in a scratch repo, the release notes, the CLI, and the
version lines of the real repo."""

from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

from stone import cli, release

REPO = Path(__file__).resolve().parents[2]
NEW = "1.12.0"
UPGRADES = "framework/upgrades.yaml"
FILES = (UPGRADES, "stone/pyproject.toml", "stone/src/stone/__init__.py", "README.md", "website/content/index.md")


def upgrades_text(released: str = "null") -> str:
    """Return a small upgrades.yaml: 1.12.0 with the given `released`, then 1.11.0."""
    return ("# The record of each release.\n"
            "versions:\n"
            "  - version: 1.12.0\n"
            "    kind: minor\n"
            f"    released: {released}\n"
            "    summary: New command stone verify runs the checks.\n"
            "    config:\n"
            "      added:\n"
            "        - {key: verify, default: none, note: \"A mapping with the optional fields.\"}\n"
            "      renamed: []\n"
            "      removed: []\n"
            "    files:\n"
            "      - {path: docs/coordinator-rules.md, change: changed, note: \"The section Local checks.\"}\n"
            "    steps:\n"
            "      - \"Run stone render.\"\n"
            "      - \"Set verify in the config.\"\n"
            "  - version: 1.11.0\n"
            "    kind: minor\n"
            "    released: 2026-12-11\n"
            "    summary: New optional keys roles and approvals.\n")


def make_repo(folder: Path, released: str = "null") -> None:
    """Write the small scratch repo at version 1.11.0."""
    files = {
        UPGRADES: upgrades_text(released),
        "stone/pyproject.toml": 'version = "1.11.0"\n',
        "stone/src/stone/__init__.py": '__version__ = "1.11.0"\n',
        "README.md": "Version 1.11.0. Text.\n",
        "website/content/index.md": "Version 1.11.0. Text.\n",
    }
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")


class ScratchRepoTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        make_repo(self.root)

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def snapshot(self) -> dict[str, bytes]:
        return {name: (self.root / name).read_bytes() for name in FILES}


class PrepTest(ScratchRepoTest):
    def run_prep(self, version: str = NEW, dry_run: bool = False) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            release.prep(self.root, version, "2026-12-13", dry_run)
        return out.getvalue()

    def test_prep_writes_the_date_and_the_version_lines(self) -> None:
        self.run_prep()
        upgrades = self.read(UPGRADES)
        self.assertIn("    released: 2026-12-13\n", upgrades)
        self.assertIn("    released: 2026-12-11\n", upgrades)
        self.assertEqual(self.read("stone/pyproject.toml"), 'version = "1.12.0"\n')
        self.assertEqual(self.read("stone/src/stone/__init__.py"), '__version__ = "1.12.0"\n')
        self.assertEqual(self.read("README.md"), "Version 1.12.0. Text.\n")
        self.assertEqual(self.read("website/content/index.md"), "Version 1.12.0. Text.\n")

    def test_dry_run_writes_nothing(self) -> None:
        before = self.snapshot()
        out = self.run_prep(dry_run=True)
        self.assertIn("would write", out)
        self.assertEqual(self.snapshot(), before)

    def test_a_second_prep_changes_nothing(self) -> None:
        self.run_prep()
        before = self.snapshot()
        out = self.run_prep()
        self.assertIn("nothing to change", out)
        self.assertEqual(self.snapshot(), before)

    def test_a_date_that_is_set_stays(self) -> None:
        make_repo(self.root, released="2026-12-12")
        self.run_prep()
        upgrades = self.read(UPGRADES)
        self.assertIn("    released: 2026-12-12\n", upgrades)
        self.assertNotIn("2026-12-13", upgrades)

    def test_only_the_newest_entry_can_be_prepped(self) -> None:
        for version in ("1.11.0", "9.9.9", "abc"):
            with self.subTest(version=version), self.assertRaises(release.ReleaseError):
                self.run_prep(version)

    def test_a_missing_version_line_writes_nothing(self) -> None:
        (self.root / "README.md").write_text("Text.\n", encoding="utf-8")
        before = self.snapshot()
        with self.assertRaises(release.ReleaseError):
            self.run_prep()
        self.assertEqual(self.snapshot(), before)
        self.assertIn("    released: null\n", self.read(UPGRADES))

    def test_real_repo_files_have_one_version_line_each(self) -> None:
        for name, lead in release.VERSION_LINES:
            with self.subTest(name=name):
                text = (REPO / name).read_text(encoding="utf-8")
                pattern = re.compile(lead + r"(\d+\.\d+\.\d+)", re.MULTILINE)
                self.assertEqual(len(pattern.findall(text)), 1)


class NotesTest(ScratchRepoTest):
    def setUp(self) -> None:
        super().setUp()
        self.entry = release.entry_of(self.root, NEW)

    def test_render_has_the_heading_summary_and_sections(self) -> None:
        lines = release.render_notes(self.entry).splitlines()
        for line in ("## Cornerstone 1.12.0", "New command stone verify runs the checks.",
                     "### Config changes", "### Generated files", "### Upgrade steps",
                     "1. Run stone render.", "2. Set verify in the config."):
            self.assertIn(line, lines)

    def test_an_entry_without_sections_has_only_heading_and_summary(self) -> None:
        text = release.render_notes({"version": NEW, "summary": "Only a summary."})
        self.assertEqual(text, "## Cornerstone 1.12.0\n\nOnly a summary.\n")

    def test_notes_writes_the_file(self) -> None:
        out_path = self.root / "notes.md"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(release.notes(self.root, NEW, out_path), 0)
        self.assertEqual(out_path.read_text(encoding="utf-8"), release.render_notes(self.entry))

    def test_notes_without_a_file_prints_the_same_text(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            release.notes(self.root, NEW, None)
        self.assertEqual(out.getvalue(), release.render_notes(self.entry))


class CliTest(ScratchRepoTest):
    def code(self, *args: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(["release", "prep", *args, "--root", str(self.root)])

    def test_dry_run_exits_0(self) -> None:
        self.assertEqual(self.code(NEW, "--dry-run"), 0)

    def test_an_unknown_version_exits_2(self) -> None:
        self.assertEqual(self.code("9.9.9"), 2)

    def test_a_bad_date_exits_2(self) -> None:
        self.assertEqual(self.code(NEW, "--date", "nope"), 2)


if __name__ == "__main__":
    unittest.main()
