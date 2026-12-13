"""`stone run`: the journal file. It holds one record for each step that ran (D150).

The journal is in the git directory, so it is not tracked and not in a protected path. The progress
file holds the facts (`passes`). The journal holds the history: when each step ran, with which commits.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

VERSION = 1
FOLDER = "cornerstone/run"
STATUSES = ("running", "paused", "failed", "done")
STATES = ("running", "done", "failed")
REASONS = ("gate", "interactive", "failure", "loop_cap", "rule", "harness")


class JournalError(Exception):
    """The journal cannot be read or written."""


def path_of(root: Path, ticket: str) -> Path:
    """Return the journal file of a ticket, in the git directory of this worktree."""
    done = subprocess.run(["git", "rev-parse", "--git-path", f"{FOLDER}/{ticket}.json"], cwd=root,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise JournalError(f"{root} is not in a git repo: {done.stderr.strip()}")
    return root / done.stdout.strip()  # an absolute result stays absolute


def new(ticket: str, profile: dict[str, Any], base: str, branch: str, harness: str,
        framework_version: str) -> dict[str, Any]:
    """Return an empty journal."""
    return {"version": VERSION, "ticket": ticket, "profile": profile["id"],
            "profile_version": str(profile.get("version", "")), "framework_version": framework_version,
            "harness": harness, "base": base, "branch": branch, "status": "running", "stop": None,
            "steps": []}


def read(path: Path) -> dict[str, Any] | None:
    """Return the journal, or None if there is none. Raise JournalError if it is not valid."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise JournalError(f"{path}: not valid JSON ({error}). Run stone run --restart.") from error
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise JournalError(f"{path}: version {data.get('version') if isinstance(data, dict) else None}, "
                           f"but this stone reads version {VERSION}.")
    if data.get("status") not in STATUSES or not isinstance(data.get("steps"), list):
        raise JournalError(f"{path}: 'status' or 'steps' is not valid. Run stone run --restart.")
    return data


def write(path: Path, data: dict[str, Any]) -> None:
    """Write the journal in one step: a new file, then a rename. A crash leaves the old file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def summary(data: dict[str, Any]) -> list[str]:
    """Return the lines that `stone run-status` prints for a journal."""
    lines = [f"Run of {data['ticket']} ({data['profile']}): {data['status']}."]
    stop = data.get("stop")
    if stop:
        lines.append(f"Stopped at step {stop.get('step')}: {stop.get('reason')}. {stop.get('detail', '')}".rstrip())
    for step in data["steps"]:
        loop = f", loop {step['loop']}" if step.get("loop") else ""
        task = f" (task {step['task']})" if step.get("task") else ""
        what = step.get("role") or step.get("gate") or step.get("kind")
        lines.append(f"  {step.get('n')}. {step.get('kind')} {what}{task}{loop}: {step.get('state')}")
    cost = sum(float(step.get("cost_usd") or 0) for step in data["steps"])
    if cost:
        lines.append(f"Cost so far: {cost:.2f} USD.")
    return lines
