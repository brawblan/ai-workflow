"""`stone check-oracles --base REF`: a change to an existing oracle needs a recorded yes of a person.

An oracle says what correct means. A change that weakens it can make wrong code pass each other check.
So the guard fails a branch that edits, deletes, renames, or stops running an oracle that the base has.
It also fails a branch that can weaken the check in another way: it changes or drops a check command of the
config, turns the required tests off, or removes a row of an approved testing strategy.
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
from stone.tests_check import STRATEGY, approved, strategy_ids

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


def _text_at(root: Path, commit: str, path: str) -> str | None:
    """The text of a file at a commit, or None if the commit does not have it."""
    if not _git(root, "ls-tree", "--name-only", commit, "--", path).strip():
        return None
    return _git(root, "show", f"{commit}:{path}")


def _config_at(root: Path, commit: str) -> dict[str, Any]:
    """The config at a commit. It is empty if the commit has none."""
    try:
        config = yaml.safe_load(_text_at(root, commit, CONFIG.as_posix()) or "")
    except yaml.YAMLError as error:
        raise GuardError(f"{CONFIG} at {commit[:12]} is not valid YAML: {error}") from error
    return config if isinstance(config, dict) else {}


def _now(root: Path) -> dict[str, Any]:
    """The config of the checkout."""
    config = read(root)
    return config if isinstance(config, dict) else {}


def _kept(entry: dict[str, Any], entries: list[dict[str, Any]]) -> bool:
    """True if a slow check of the base is still there: the same command, for each of its paths or more."""
    return any(other.get("run") == entry.get("run") and all(path in other["paths"] for path in entry["paths"])
               for other in entries)


def _slow_entries(config: dict[str, Any]) -> list[dict[str, Any]]:
    """The slow checks that have a command and paths. A bad config at the base must not stop the guard."""
    value = config.get("slow_checks")
    return [entry for entry in value if isinstance(entry, dict) and isinstance(entry.get("paths"), list)
            ] if isinstance(value, list) else []


def _weaker_config(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """What the config of the branch does that can weaken the check. A new command cannot."""
    found = [f"changes or drops '{key}'" for key in ("check", "docs_check") if key in old and new.get(key) != old[key]]
    if not all(_kept(entry, _slow_entries(new)) for entry in _slow_entries(old)):
        found.append("changes or drops a slow check")
    if old.get("testing") != OFF and new.get("testing") == OFF:
        found.append(f"sets 'testing: {OFF}'")
    return found


def _removed_rows(root: Path, fork: str) -> list[str]:
    """The IDs that the approved strategy of the base has, and the approved one of the checkout does not.

    While `testing` is on, K27 fails a branch that removes the strategy or its approval, and no trailer passes that.
    So this does not look. `testing: none` needs its own yes."""
    old = _text_at(root, fork, STRATEGY)
    if old is None or not approved(old) or _config_at(root, fork).get("testing") == OFF:
        return []
    path = root / STRATEGY
    new = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if not approved(new):
        return []
    return sorted(set(strategy_ids(old)[0]) - set(strategy_ids(new)[0]))


def weakened(root: Path, fork: str) -> dict[str, str]:
    """Return {path: what the branch does to it} for the config and the testing strategy."""
    found = {}
    if changes := _weaker_config(_config_at(root, fork), _now(root)):
        found[CONFIG.as_posix()] = ", and ".join(changes)
    if rows := _removed_rows(root, fork):
        found[STRATEGY] = f"no longer has {', '.join(rows)}"
    return found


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
    old_folders = folders_of(_config_at(root, fork).get(KEY))
    new_folders = folders_of(_now(root).get(KEY))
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
        changes = weakened(root, fork) | touched(root, fork)
        messages = _git(root, "log", "--format=%B", f"{base}..HEAD")
    except (GuardError, ConfigError) as error:
        return [Line(f"oracle guard: FAIL: {error}", True)]
    lines = [Line(f"oracle guard: {path} {what}, with a recorded yes.", False) if has_yes(messages, path) else
             Line(f"oracle guard: FAIL: {path} {what}. Ask the person first. Say what is no longer proven. "
                  f"After their yes, add the trailer '{TRAILER}: {path} <their words>' to a commit.", True)
             for path, what in sorted(changes.items())]
    return lines or [Line(f"oracle guard: no existing oracle changed since {base}, and the check is not weaker.", False)]
