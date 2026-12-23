"""`stone check-oracles --base REF`: a change to an existing oracle needs a recorded yes of a person.

An oracle says what correct means. A change that weakens it can make wrong code pass each other check.
So the guard fails a branch that edits, deletes, renames, or stops running an oracle that the base has.
The yes is a trailer in a commit of the branch, one for each path:

    Oracle-change: tests/oracles/price.py The owner said "drop the old tax rule" on 2026-12-23.

A new oracle needs no yes. The folders come from the base, so a branch cannot first drop a folder from
the `oracles` key and then edit the files in it.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from stone.config import CONFIG, DEFAULT_ORACLES, OFF, ConfigError, read

KEY = "oracles"
TRAILER = "Oracle-change"


@dataclass(frozen=True)
class Line:
    """One output line. 'failed' is True if the line makes the check fail."""
    text: str
    failed: bool


class GuardError(Exception):
    """The guard cannot compare the branch with the base. It must fail, not pass."""


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          errors="surrogateescape")
    if done.returncode != 0:
        raise GuardError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def _value_at(root: Path, commit: str) -> Any:
    """The value of the 'oracles' key at a commit, or None if the commit has no config or no key."""
    if not _git(root, "ls-tree", "--name-only", commit, "--", CONFIG.as_posix()).strip():
        return None
    try:
        config = yaml.safe_load(_git(root, "show", f"{commit}:{CONFIG.as_posix()}"))
    except yaml.YAMLError as error:
        raise GuardError(f"{CONFIG} at {commit[:12]} is not valid YAML: {error}") from error
    return _value(config)


def _value(config: Any) -> Any:
    return config.get(KEY) if isinstance(config, dict) else None


def folders_of(value: Any) -> list[str]:
    """The folders of a value of the 'oracles' key, each with one '/' at the end."""
    if value is None:
        return [DEFAULT_ORACLES]
    if value == OFF:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise GuardError(f"{CONFIG}: '{KEY}' must be none, or a list of folders.")
    return [f"{PurePosixPath(item)}/" for item in value]


def touched(root: Path, fork: str) -> dict[str, str]:
    """Return {path: what the branch does to it} for each oracle of the commit where the branch started.

    The new state is the checkout. So an edit that is not committed fails too.
    """
    old_folders = folders_of(_value_at(root, fork))
    new_folders = folders_of(_value(read(root)))
    old_files = _git(root, "ls-tree", "-r", "-z", "--name-only", fork, "--", *old_folders) if old_folders else ""
    if not old_files:
        return {}
    found = {folder: "is no longer in the 'oracles' key" for folder in old_folders
             if folder not in new_folders and any(name.startswith(folder) for name in old_files.split("\0"))}
    diff = _git(root, "diff", "--name-status", "--no-renames", "--diff-filter=a", "-z", fork, "--", *old_folders)
    fields = diff.split("\0")
    for status, path in zip(fields[::2], fields[1::2]):
        found[path] = "is deleted" if status == "D" else "is changed"
    return found


def has_yes(messages: str, path: str) -> bool:
    """True if a commit message has the trailer for this path, with words after the path."""
    return bool(re.search(rf"^(?i:{TRAILER}):[ \t]*{re.escape(path)}[ \t]+\S", messages, re.MULTILINE))


def run(root: Path, base: str) -> list[Line]:
    """The lines of the guard. A comparison that cannot run is a failure."""
    try:
        fork = _git(root, "merge-base", base, "HEAD").strip()
        changes = touched(root, fork)
        messages = _git(root, "log", "--format=%B", f"{base}..HEAD")
    except (GuardError, ConfigError) as error:
        return [Line(f"oracle guard: FAIL: {error}", True)]
    lines = [Line(f"oracle guard: {path} {what}, with a recorded yes.", False) if has_yes(messages, path) else
             Line(f"oracle guard: FAIL: {path} {what}. Ask the person first. Say what the oracle no longer expects. "
                  f"After their yes, add the trailer '{TRAILER}: {path} <their words>' to a commit.", True)
             for path, what in sorted(changes.items())]
    return lines or [Line(f"oracle guard: no existing oracle changed since {base}.", False)]
