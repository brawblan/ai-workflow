"""`stone run`: start one role in a fresh headless session and read its result (D152).

The command is the argument list that the adapter file gives (`run_adapter`). This module adds the
prompt, the model, a minimal environment, a time limit, and the parse of the output.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from stone import evals, run_adapter

BUDGET_USD = 5
TIMEOUT_MIN = 45
PASS_ENV = ("PATH", "HOME", "TERM", "LANG", "TZ", "USER", "SHELL", "TMPDIR")  # no token of the git host
ROLE_TEXT = {
    "implementer": "Change the code to meet the task.",
    "tester": "Write the tests for the task. Read the diff against {base}.",
    "reviewer": "Review the diff against {base}. The decision log is {plans}{ticket}.decisions.md.",
}


@dataclass(frozen=True)
class Result:
    """What one role run gave."""

    exit: int | None  # None: the time limit stopped it
    report: str
    cost_usd: float
    turns: int
    session: str
    log: Path


def model_of(framework: Path, config: dict[str, Any], harness: str, role: str, override: dict[str, str]) -> str:
    """Return the model of a role: the override, or `defaults.role_models` of the model profile."""
    if role in override:
        return override[role]
    path = framework / "adapters" / harness / "models" / f"{config.get('model_profile', '')}.yaml"
    models = ((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("defaults") or {}).get("role_models") \
        if path.is_file() else None
    return str((models or {}).get(role) or "")


def prompt(role: str, ticket: str, config: dict[str, Any], base: str, task: dict[str, Any] | None,
           extra: str = "") -> str:
    """Return the prompt of a role. It gives paths and ids, not ticket text: the role reads the ticket itself."""
    paths = config.get("paths") or {}
    plans = str(paths.get("plans") or "docs/plans/").replace("{id}", ticket)
    tickets = config.get("tickets") or {}
    where = (f"The ticket is the file {str(tickets['path']).replace('{id}', ticket)}."
             if tickets.get("source") == "file" and tickets.get("path") else f"The ticket is {ticket}.")
    parts = [where, f"The plan, if there is one, is {plans}{ticket}.md."]
    if task:
        parts.append(f"Your task is {task['id']}: {task['description']} Test steps: {'; '.join(task['test_steps'])}")
    parts.append(ROLE_TEXT.get(role, "").format(base=base, plans=plans, ticket=ticket))
    parts += [extra, "Do this one job. Commit your work. Then end the session."]
    return " ".join(part for part in parts if part)


def environment(extra: dict[str, str]) -> dict[str, str]:
    """Return the environment of a role: a short list of variables, and the variables of the adapter."""
    return {**{name: os.environ[name] for name in PASS_ENV if name in os.environ}, **extra}


def run_role(framework: Path, harness: str, data: dict[str, Any], values: dict[str, Any], cwd: Path,
             log: Path, timeout_min: int = TIMEOUT_MIN) -> Result:
    """Start the role, wait for it, write the full output to `log`, and return the parsed result."""
    tools = run_adapter.tools_of(framework, harness, data, values["role"])
    command = run_adapter.argv(data, values, tools)
    code, out, err = evals._harness(command, cwd, environment(run_adapter.env(data, values)), timeout_min * 60)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(f"$ {' '.join(command[:-1])} <prompt>\n{out}\n--- stderr ---\n{err}\n", encoding="utf-8")
    folder = framework / "adapters" / harness
    parser = evals.load_parser(run_adapter.path_of(framework, harness), folder, data)
    got = parser.parse(out, data.get("output") or {}, data.get("output_where"))
    return Result(code, str(got.get("report") or ""), float(got.get("cost_usd") or 0), int(got.get("turns") or 0), str(got.get("session") or ""), log)


def head(root: Path) -> str:
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    return done.stdout.strip()


def dirty(root: Path) -> list[str]:
    """Return the changed and untracked files, one line each."""
    done = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True)
    return done.stdout.splitlines()


def is_ancestor(root: Path, commit: str) -> bool:
    """Return True if `commit` is in the history of HEAD."""
    return bool(commit) and subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=root,
                                           capture_output=True).returncode == 0
