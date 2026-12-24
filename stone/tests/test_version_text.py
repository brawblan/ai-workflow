"""The home page version line must match the stone version."""

from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

import stone

REPO = Path(__file__).resolve().parents[2]
FILES = ("README.md", "website/content/index.md")
PATTERN = re.compile(r"^Version (\d+\.\d+\.\d+)\. ")


def _versions(name: str) -> list[str]:
    text = (REPO / name).read_text(encoding="utf-8")
    found = []
    for line in text.splitlines():
        match = PATTERN.match(line)
        if match:
            found.append(match.group(1))
    return found


def _hint(name: str) -> str:
    return (
        f"{name}: update the 'Version X.Y.Z.' line "
        "with release.sh."
    )


class VersionTextTest(unittest.TestCase):
    def test_the_version_lines_match(self) -> None:
        data = tomllib.loads((REPO / "stone" / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(data["project"]["version"], stone.__version__)
        for name in FILES:
            with self.subTest(file=name):
                self.assertEqual(_versions(name), [stone.__version__], _hint(name))


if __name__ == "__main__":
    unittest.main()
