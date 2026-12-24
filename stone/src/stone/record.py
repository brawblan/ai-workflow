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


def path_of(root: Path, base: str, settings: dict[str, object]) -> Path:
    """Return the file of a pass: the commit, and a hash of each other thing that can change the result."""
    commit = _git(root, "rev-parse", "HEAD")
    facts = [__version__, _git(root, "rev-parse", f"{base}^{{commit}}"), settings]
    digest = hashlib.sha256(json.dumps(facts, sort_keys=True).encode("utf-8")).hexdigest()
    return root / _git(root, "rev-parse", "--git-common-dir") / FOLDER / f"{commit}-{digest}"


def _is_new(path: Path) -> bool:
    return 0 <= time.time() - path.stat().st_mtime < MAX_AGE


def passed_at(path: Path, commands: list[str]) -> str:
    """Return the time of a pass that had all these commands, or an empty text if no such pass counts."""
    try:
        if not _is_new(path) or not set(commands) <= set(json.loads(path.read_text(encoding="utf-8"))):
            return ""
        return time.strftime("%H:%M", time.localtime(path.stat().st_mtime))
    except (OSError, ValueError):  # no file, or a file that another run writes now
        return ""


def forget(path: Path) -> None:
    """Remove each pass of the commit. Call it before a run and after a failure, so that a failure leaves no pass."""
    commit = path.name.partition("-")[0]
    for other in path.parent.glob(f"{commit}-*"):
        other.unlink(missing_ok=True)


def save(path: Path, commands: list[str]) -> None:
    """Save a pass, and remove each one that is too old. A problem here does not change the result of the check."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(commands), encoding="utf-8")
        for other in path.parent.iterdir():
            if not _is_new(other):
                other.unlink(missing_ok=True)
    except OSError as error:
        print(f"note: the pass is not saved, so a push can run the check again: {error}")
