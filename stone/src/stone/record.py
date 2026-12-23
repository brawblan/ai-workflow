"""A record that the check of a commit passed, so that the pre-push hook does not repeat a check that just ran.

A record is a small file in the .git folder of this computer. CI has no record and never reads one. A check can
depend on something outside the commit, such as a new package version, so a record is good for a few hours only.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

from stone import __version__

FOLDER = "cornerstone/passed"
MAX_AGE = 4 * 60 * 60  # seconds


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def path_of(root: Path, base: str, commands: list[str], settings: dict[str, object]) -> Path:
    """Return the file of a pass. Its name changes with each thing that can change the result."""
    facts = [__version__, _git(root, "rev-parse", "HEAD"), _git(root, "rev-parse", f"{base}^{{commit}}"),
             commands, settings]
    name = hashlib.sha256(json.dumps(facts, sort_keys=True).encode("utf-8")).hexdigest()
    return root / _git(root, "rev-parse", "--git-common-dir") / FOLDER / name


def _is_new(path: Path) -> bool:
    return 0 <= time.time() - path.stat().st_mtime < MAX_AGE


def passed_at(path: Path) -> str:
    """Return the time of the pass, or an empty text if there is no pass that still counts."""
    return time.strftime("%H:%M", time.localtime(path.stat().st_mtime)) if path.is_file() and _is_new(path) else ""


def save(path: Path) -> None:
    """Save a pass, and remove each record that no longer counts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    for other in path.parent.iterdir():
        if not _is_new(other):
            other.unlink(missing_ok=True)
