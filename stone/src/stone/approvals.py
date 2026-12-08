"""The `roles` and `approvals` keys: who fills each role, and who passes each step (D138)."""
from __future__ import annotations

from typing import Any

ROLES_KEY = "roles"
APPROVALS_KEY = "approvals"
PROTECTED_CLASSES = {"tests", "checks", "harness", "instructions", "specs", "all"}
ACTORS = ("human", "agent", "any")
# What a role may change. The first five classes are protected paths (K6). The rest are not.
CLASSES = ("tests", "checks", "harness", "instructions", "specs", "source", "plans", "reports", "ticket")

DEFAULT_ROLES: dict[str, dict[str, Any]] = {
    "shaper": {"actor": "any", "may_change": ["ticket"], "note": "Interviews the author until the ticket is ready."},
    "planner": {"actor": "any", "may_change": ["plans"], "note": "Writes the plan."},
    "implementer": {"actor": "any", "may_change": ["source"], "note": "Changes the code. Never changes a protected path."},
    "tester": {"actor": "any", "may_change": ["tests"], "note": "Writes the tests and the oracles."},
    "reviewer": {"actor": "any", "may_change": [], "note": "Reports findings. Changes no file."},
    "investigator": {"actor": "any", "may_change": ["reports"], "note": "Reads, runs, and reports."},
    "generator": {"actor": "any", "may_change": ["checks", "harness", "instructions", "specs"], "note": "Commits `stone render` and `stone upgrade` output only."},
    "maintainer": {"actor": "any", "may_change": ["checks", "harness", "instructions", "specs"],
                   "note": "Changes CI, checks, harness files, and instruction files."},
    "human": {"actor": "human", "may_change": ["all"], "note": "A person. May change any path."},
}

APPROVERS = {"g1": ("human", "check", "agent"), "g2": ("human", "agent"), "g4": ("human", "agent"),
             "protected_paths": ("human", "agent"), "waivers": ("human", "agent")}
NOT_CONFIGURABLE = {"g3": "G3 is checks only (gates.md rule 1).",
                    "g5": "G5 stays human for each destructive action (P9)."}
EVIDENCE = {
    "checks_pass": "All checks of the PR pass (G3).",
    "reviewer_report": "A reviewer in a fresh session reported, and no finding has severity high.",
    "confidence_high": "The PR body states confidence high.",
    "human_review": "A person reviewed the diff and approved it on the host (code owner review).",
    "no_protected_path": "The diff changes no protected path.",
    "no_waiver": "The PR body has no waiver heading.",
    "under_size_limit": "The diff is under the size limit (K7).",
}
# The least evidence for an agent approver. A repo can add to it, never remove from it.
FLOOR = {
    "g1": ("checks_pass",),
    "g2": ("checks_pass", "reviewer_report"),
    "g4": ("checks_pass", "reviewer_report", "confidence_high", "no_protected_path", "no_waiver",
           "under_size_limit"),
    "protected_paths": ("checks_pass", "reviewer_report", "human_review"),
    "waivers": ("checks_pass", "reviewer_report", "confidence_high"),
}
WAIVER_ITEMS = ("no_waiver", "under_size_limit")  # G4 needs these only while a person gives waivers
STEP_NAMES = {"g1": "G1 (ready)", "g2": "G2 (plan approved)", "g4": "G4 (change approved)",
              "protected_paths": "A change to a protected path", "waivers": "A waiver (P10, K22, K24, K25). A K6 waiver stays with a person"}


def _mapping(config: dict[str, Any], key: str) -> dict[str, Any]:
    value = config.get(key)
    return value if isinstance(value, dict) else {}


def configured(config: dict[str, Any]) -> bool:
    """True if the repo sets `roles` or `approvals`."""
    return ROLES_KEY in config or APPROVALS_KEY in config


def roles(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return the default roles, with each entry that the repo config replaces."""
    merged = {name: dict(entry) for name, entry in DEFAULT_ROLES.items()}
    for name, entry in _mapping(config, ROLES_KEY).items():
        if isinstance(entry, dict):
            merged[str(name)] = {"actor": "any", "may_change": [], "note": "", **entry}
    return merged


def _floor(config: dict[str, Any], name: str) -> list[str]:
    """Return the floor of the evidence of a step."""
    floor = list(FLOOR.get(name, ()))
    if name == "g4" and _entry(config, "waivers").get("approver") == "agent":
        floor = [item for item in floor if item not in WAIVER_ITEMS]  # the waivers step guards them
    return floor


def _entry(config: dict[str, Any], name: str) -> dict[str, Any]:
    entry = _mapping(config, APPROVALS_KEY).get(name)
    return entry if isinstance(entry, dict) else {}


def step(config: dict[str, Any], name: str) -> dict[str, Any]:
    """Return the approver and the evidence of a step. The default is a human, as before."""
    entry = _entry(config, name)
    approver = entry.get("approver") or ("profile" if name == "g1" else "human")
    evidence = _floor(config, name) if approver == "agent" else []
    evidence += [item for item in entry.get("evidence") or [] if item not in evidence]
    return {"approver": approver, "evidence": evidence}


def agent_steps(config: dict[str, Any]) -> list[str]:
    """Return the steps that an agent may pass, in a fixed order."""
    return [name for name in APPROVERS if step(config, name)["approver"] == "agent"]


def _one_role_problems(name: str, entry: Any) -> list[str]:
    where = f"{ROLES_KEY}.{name}"
    if not isinstance(entry, dict):
        return [f"{where} must be a mapping with actor, may_change, and note."]
    found = []
    if entry.get("actor", "any") not in ACTORS:
        found.append(f"{where}.actor must be one of: {', '.join(ACTORS)}.")
    may = entry.get("may_change", [])
    if not isinstance(may, list) or any(item not in (*CLASSES, "all") for item in may):
        found.append(f"{where}.may_change must be a list of: {', '.join((*CLASSES, 'all'))}.")
    elif name == "implementer" and set(may) & PROTECTED_CLASSES:
        found.append(f"{where} must not change a protected path (P2). Remove it from may_change.")
    return found


def _role_problems(config: dict[str, Any]) -> list[str]:
    if ROLES_KEY not in config:
        return []
    if not isinstance(config[ROLES_KEY], dict):
        return [f"{ROLES_KEY} must be a mapping of role names."]
    return [problem for name, entry in config[ROLES_KEY].items() for problem in _one_role_problems(name, entry)]


def _step_problems(name: str, entry: Any) -> list[str]:
    where = f"{APPROVALS_KEY}.{name}"
    if name in NOT_CONFIGURABLE:
        return [f"{where} is not configurable. {NOT_CONFIGURABLE[name]}"]
    if name not in APPROVERS:
        return [f"{where} is not a step. Use one of: {', '.join(APPROVERS)}."]
    if not isinstance(entry, dict):
        return [f"{where} must be a mapping with approver and evidence."]
    found = []
    approver = entry.get("approver", "profile" if name == "g1" else "human")
    if approver not in (*APPROVERS[name], *(("profile",) if name == "g1" else ())):
        found.append(f"{where}.approver must be one of: {', '.join(APPROVERS[name])}.")
    evidence = entry.get("evidence", [])
    if not isinstance(evidence, list) or any(not isinstance(item, str) or item not in EVIDENCE for item in evidence):
        found.append(f"{where}.evidence must be a list of: {', '.join(EVIDENCE)}.")
    return found


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `roles` and `approvals` values."""
    found = _role_problems(config)
    if APPROVALS_KEY not in config:
        return found
    block = config[APPROVALS_KEY]
    if not isinstance(block, dict):
        return found + [f"{APPROVALS_KEY} must be a mapping."]
    for name, entry in block.items():
        found += _step_problems(str(name), entry)
    defined = roles(config)
    for name in agent_steps(config):
        if name == "protected_paths" and not any(
                entry["actor"] != "human" and {"checks", "harness", "instructions"} & set(entry["may_change"])
                for entry in defined.values()):
            found.append(f"{APPROVALS_KEY}.protected_paths is agent, but no role with actor agent or any "
                         "may change a protected path. Add a maintainer role.")
    return found


def roles_section(config: dict[str, Any]) -> list[str]:
    """Return the Markdown lines of the roles table for the rules file."""
    lines = ["## Roles", "", "A commit has a `Role:` trailer with one of these values (K6).", "",
             "| Role | Actor | May change | Note |", "| --- | --- | --- | --- |"]
    for name, entry in roles(config).items():
        may = ", ".join(entry["may_change"]) or "none"
        lines.append(f"| `{name}` | {entry['actor']} | {may} | {entry['note']} |")
    return lines


def steps_section(config: dict[str, Any]) -> list[str]:
    """Return the Markdown lines for the steps that an agent may pass, or [] if there are none."""
    names = agent_steps(config)
    if not names:
        return []
    lines = ["## Steps that you may pass", "",
             "The person let an agent pass these steps. Pass a step only if each item of its evidence is true.",
             "A step is never passed by the role or the session that made the work. "
             "If one item is not true, ask the person.", ""]
    for name in names:
        lines.append(f"- {STEP_NAMES[name]}. Evidence:")
        lines += [f"  - `{item}`: {EVIDENCE[item]}" for item in step(config, name)["evidence"]]
    return lines
