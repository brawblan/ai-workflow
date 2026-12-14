"""`stone run`: the `run` key of a profile, the step list, and the progress file (D150)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone.markdown import split_frontmatter

KEY = "run"
GATES = ("G1", "G2", "G4")  # G3 is a `checks` step. G5 is a destructive action: a person does it (P9).
INTERACTIVE = ("shaper", "planner")  # roles that interview a person: the runner never starts them
MUST_RUN = ("implementer", "tester", "reviewer")  # a profile that lists one of these must run it
KINDS = ("role", "gate", "checks", "expect", "each")
EXPECT = ("fail", "pass")
STAGE_STEP = {"shape": "G1", "plan": "planner", "build": "implementer", "test": "tester",
              "verify": "G3", "review": "reviewer"}
EACH = "task"
DEFAULT_PLANS = "docs/plans/"


class RunPlanError(Exception):
    """An input is not valid. The command stopped."""


@dataclass(frozen=True)
class Step:
    """One step of a run. `task` is set for a step inside an `each` group."""

    n: int
    kind: str  # role, gate, checks, or expect
    name: str  # a role name, a gate name, or `fail` or `pass` for an expect step
    task: str | None = None
    on_fail: str | None = None

    @property
    def interactive(self) -> bool:
        return self.kind == "role" and self.name in INTERACTIVE

    def label(self) -> str:
        where = f" (task {self.task})" if self.task else ""
        return f"{self.kind} {self.name}{where}"


def problems(profile: dict[str, Any]) -> list[str]:
    """Return what is wrong with the `run` key of a profile. A profile with no key has no problem."""
    if KEY not in profile:
        return []
    steps, roles, gates = profile[KEY], list(profile.get("roles") or []), profile.get("gates") or {}
    if not isinstance(steps, list) or not steps:
        return ["The run key must be a list of steps."]
    found: list[str] = []
    seen: list[str] = []
    _walk(steps, roles, gates, found, seen, nested=False)
    for role in MUST_RUN:
        if role in roles and role not in seen:
            found.append(f"The profile lists the role '{role}', but run has no step for it.")
    return found


def _walk(steps: list[Any], roles: list[str], gates: dict[str, Any], found: list[str],
          seen: list[str], nested: bool) -> None:
    for step in steps:
        keys = sorted(set(step) & set(KINDS)) if isinstance(step, dict) else []
        if len(keys) != 1:
            found.append(f"A run step must have one of {list(KINDS)}: {step!r}.")
            continue
        kind, value = keys[0], step[keys[0]]
        if (extra := set(step) - {kind, "steps", "on_fail"}):
            found.append(f"The run step {step!r} has an unknown key: {sorted(extra)}.")
        if kind == "each":
            _each(step, roles, gates, found, seen, nested)
        else:
            found.extend(_one(kind, value, step, roles, gates))
            seen.extend([value] if kind == "role" else [])


def _one(kind: str, value: Any, step: dict[str, Any], roles: list[str], gates: dict[str, Any]) -> list[str]:
    """Return the problems of one `role`, `gate`, `expect`, or `checks` step."""
    if kind == "expect":
        return [] if value in EXPECT else [f"The run expect step must be one of {list(EXPECT)}, not '{value}'."]
    if kind == "role":
        return [] if value in roles else [f"The run role '{value}' is not in the roles of the profile."]
    if kind == "gate":
        ok = value in GATES and value in gates
        return [] if ok else [f"The run gate '{value}' must be one of {list(GATES)} and in gates of the profile."]
    found = [] if value == "G3" else [f"The run checks step must be G3, not '{value}'."]
    return found + ([] if step.get("on_fail") in roles else ["The checks step needs on_fail: a role of the profile."])


def _each(step: dict[str, Any], roles: list[str], gates: dict[str, Any], found: list[str],
          seen: list[str], nested: bool) -> None:
    inner = step.get("steps")
    if nested or step["each"] != EACH or not isinstance(inner, list) or not inner:
        found.append(f"An each step must be 'each: {EACH}' with a list of steps, and it cannot nest.")
    else:
        _walk(inner, roles, gates, found, seen, nested=True)


def load_profile(framework: Path, name: str) -> dict[str, Any]:
    """Return the front matter of a profile. Raise RunPlanError if it is missing or has no run key."""
    path = framework / "profiles" / f"{name}.md"
    if not path.is_file():
        raise RunPlanError(f"{path}: no file. Use a profile id.")
    data = split_frontmatter(path.read_text(encoding="utf-8"))[0]
    if KEY not in data:
        raise RunPlanError(f"The profile '{name}' has no run key, so the runner cannot start it.")
    if (found := problems(data)):
        raise RunPlanError(f"The run key of '{name}' is not valid: {found[0]}")
    return data


def expand(profile: dict[str, Any], tasks: list[str] | None) -> list[Step]:
    """Return the steps of a run. An `each` group repeats for each task. With no task list, once, with no task."""
    out: list[Step] = []

    def add(steps: list[dict[str, Any]], task: str | None) -> None:
        for step in steps:
            if "each" in step:
                for name in (tasks if tasks is not None else [None]):
                    add(step["steps"], name)
                continue
            kind = next(key for key in ("role", "gate", "checks", "expect") if key in step)
            out.append(Step(len(out) + 1, kind, step[kind] if kind != "checks" else "G3", task, step.get("on_fail")))

    add(profile[KEY], None)
    return out


def select(steps: list[Step], start: str | None, end: str | None, task: str | None) -> list[Step]:
    """Return the steps from `start` to `end` that belong to `task`. A name is a role, a gate, or a stage."""
    def first(name: str, after: int) -> int:
        wanted = STAGE_STEP.get(name, name)
        for index, step in enumerate(steps):
            if index >= after and wanted in (step.name, f"{step.kind}:{step.name}"):
                return index
        raise RunPlanError(f"No step named '{name}'. Use a role, a gate, or a stage of the profile.")

    if task is not None and all(step.task is None for step in steps):
        raise RunPlanError("This profile has no tasks, so --task does not apply.")
    low = first(start, 0) if start else 0
    high = first(end, low) if end else len(steps) - 1
    return [step for step in steps[low:high + 1] if task is None or step.task in (None, task)]


def progress_path(root: Path, config: dict[str, Any], ticket: str) -> Path:
    """Return the progress file of a ticket: `<paths.plans><id>.progress.json`."""
    plans = str((config.get("paths") or {}).get("plans") or DEFAULT_PLANS).replace("{id}", ticket)
    return root / plans / f"{ticket}.progress.json"


def read_progress(path: Path) -> list[dict[str, Any]]:
    """Return the tasks of a progress file. Raise RunPlanError if the file is missing or not valid."""
    if not path.is_file():
        raise RunPlanError(f"{path}: no file. The planner writes it.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise RunPlanError(f"{path}: not valid JSON ({error}).") from error
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list) or not tasks:
        raise RunPlanError(f"{path}: 'tasks' must be a list with one task or more.")
    ids: list[str] = []
    for task in tasks:
        if not _valid_task(task, ids):
            raise RunPlanError(f"{path}: each task needs a unique id, description, test_steps, and passes: {task!r}.")
        ids.append(task["id"])
    return tasks


def _valid_task(task: Any, ids: list[str]) -> bool:
    return (isinstance(task, dict) and isinstance(task.get("id"), str) and task["id"] not in ids
            and isinstance(task.get("description"), str) and isinstance(task.get("passes"), bool)
            and isinstance(task.get("test_steps"), list))


def set_passes(path: Path, task: str, value: bool) -> None:
    """Set `passes` of one task. Keep the other keys and their order. The runner is the only caller (rule 1)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    read_progress(path)
    for item in data["tasks"]:
        if item["id"] == task:
            item["passes"] = value
            break
    else:
        raise RunPlanError(f"{path}: no task '{task}'.")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
