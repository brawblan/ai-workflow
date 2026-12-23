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
from pathlib import Path
from typing import Any

import yaml

from stone.oracles_check import CONFIG, CONFIG_KEY, DEFAULT_FOLDER, OFF, Line

TRAILER = "Oracle-change"
YES = re.compile(rf"^{TRAILER}:[ \t]+(?P<path>\S+)[ \t]+(?P<words>\S.*)$", re.MULTILINE)


class GuardError(Exception):
    """The guard cannot compare the branch with the base. It must fail, not pass."""


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        raise GuardError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def _config_at(root: Path, commit: str) -> dict[str, Any]:
    """The repo config at a commit, or an empty map if the commit has none."""
    if not _git(root, "ls-tree", "--name-only", commit, "--", CONFIG.as_posix()).strip():
        return {}
    try:
        config = yaml.safe_load(_git(root, "show", f"{commit}:{CONFIG.as_posix()}"))
    except yaml.YAMLError as error:
        raise GuardError(f"{CONFIG} at {commit[:12]} is not valid YAML: {error}") from error
    return config if isinstance(config, dict) else {}


def folders_of(config: dict[str, Any]) -> list[str]:
    """The oracle folders of a config, each with a '/' at the end."""
    value = config.get(CONFIG_KEY)
    if value is None:
        return [DEFAULT_FOLDER]
    if value == OFF:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise GuardError(f"{CONFIG}: '{CONFIG_KEY}' must be none, or a list of folders.")
    return [item.removeprefix("./").rstrip("/") + "/" for item in value]


def touched(root: Path, base: str) -> dict[str, str]:
    """Return {path: what the branch does to it} for each oracle that the base has."""
    fork = _git(root, "merge-base", base, "HEAD").strip()
    old_folders = folders_of(_config_at(root, fork))
    new_folders = folders_of(_config_at(root, "HEAD"))
    if not old_folders:
        return {}
    old_files = _git(root, "ls-tree", "-r", "-z", "--name-only", fork, "--", *old_folders)
    if not old_files:
        return {}
    found = {folder: "is no longer in the 'oracles' key" for folder in old_folders
             if folder not in new_folders and any(name.startswith(folder) for name in old_files.split("\0"))}
    diff = _git(root, "diff", "--name-status", "--no-renames", "--diff-filter=a", "-z", fork, "HEAD", "--", *old_folders)
    fields = diff.split("\0")
    for status, path in zip(fields[::2], fields[1::2]):
        found[path] = "is deleted" if status == "D" else "is changed"
    return found


def approved(root: Path, base: str) -> set[str]:
    """The paths that a commit of the branch names in a trailer, with the words of the yes."""
    return {match["path"] for match in YES.finditer(_git(root, "log", "--format=%B", f"{base}..HEAD"))}


def run(root: Path, base: str) -> list[Line]:
    """The lines of the guard. A comparison that cannot run is a failure."""
    try:
        changes, yes = touched(root, base), approved(root, base)
    except GuardError as error:
        return [Line(f"oracle guard: FAIL: {error}", True)]
    lines = [Line(f"oracle guard: {path} {what}, with a recorded yes.", False) if path in yes else
             Line(f"oracle guard: FAIL: {path} {what}. Ask the person first. Say what the oracle no longer expects. "
                  f"After their yes, add the trailer '{TRAILER}: {path} <their words>' to a commit.", True)
             for path, what in sorted(changes.items())]
    return lines or [Line(f"oracle guard: no existing oracle changed since {base}.", False)]
