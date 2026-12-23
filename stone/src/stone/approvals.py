"""The `roles` and `approvals` keys: who fills each role, and who passes each step (D138)."""
from __future__ import annotations

import json
from pathlib import Path
from string import Template
from typing import Any

ROLES_KEY = "roles"
APPROVALS_KEY = "approvals"
PROTECTED_CLASSES = {"tests", "checks", "harness", "instructions", "specs", "all"}
ACTORS = ("human", "agent", "any")
ENFORCE = ("loose", "strict")
SINCE = (1, 13, 0)  # the first framework tag with one yes: an agent passes the steps after the plan (D162)
AGENT_STEPS = ("g4", "protected_paths", "waivers")  # the steps that an agent passes by default from SINCE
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
    "tester_commit": "The PR has a commit with Role: tester, or the diff changes only documents (K26).",
    "confidence_high": "The PR body states confidence high.",
    "human_review": "A person reviewed the diff and approved it on the host (code owner review).",
    "no_protected_path": "The diff changes no protected path.",
    "no_waiver": "The PR body has no waiver heading.",
    "under_size_limit": "The diff is under the size limit (K7).",
    "no_oracle_change": "The diff edits or deletes no existing oracle file, and the `oracles` key keeps each folder.",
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


def one_yes(config: dict[str, Any]) -> bool:
    """True from framework_version 1.13.0: the person says yes once, and an agent passes the later steps."""
    try:
        return tuple(int(part) for part in str(config.get("framework_version")).split(".")) >= SINCE
    except ValueError:
        return False


def _approver(config: dict[str, Any], name: str) -> str:
    default = "agent" if name in AGENT_STEPS and one_yes(config) else "profile" if name == "g1" else "human"
    return _entry(config, name).get("approver") or default


def _one_yes_floor(config: dict[str, Any], name: str) -> list[str]:
    """Return the floor from 1.13.0. G4 keeps the guard of each step that stays with a person."""
    floor = ["checks_pass", "reviewer_report"]
    if name != "g4":
        return floor
    floor.append("no_oracle_change")
    if _approver(config, "protected_paths") == "human":
        floor.append("no_protected_path")
    if _approver(config, "waivers") == "human":
        floor += list(WAIVER_ITEMS)
    return floor


def _floor(config: dict[str, Any], name: str) -> list[str]:
    """Return the floor of the evidence of a step."""
    if name in AGENT_STEPS and one_yes(config):
        return _one_yes_floor(config, name)
    floor = list(FLOOR.get(name, ()))
    if name == "g4" and _entry(config, "waivers").get("approver") == "agent":
        floor = [item for item in floor if item not in WAIVER_ITEMS]  # the waivers step guards them
    return floor


def _entry(config: dict[str, Any], name: str) -> dict[str, Any]:
    entry = _mapping(config, APPROVALS_KEY).get(name)
    return entry if isinstance(entry, dict) else {}


def step(config: dict[str, Any], name: str) -> dict[str, Any]:
    """Return the approver and the evidence of a step. Before 1.13.0 the default is a human."""
    entry = _entry(config, name)
    approver = _approver(config, name)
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


def enforce(config: dict[str, Any]) -> str:
    """Return `loose` (default: K6 checks only the implementer) or `strict` (K6 limits each role)."""
    return str(_mapping(config, APPROVALS_KEY).get("enforce") or "loose")


# K6 code for approvals.enforce: strict. The template has hooks for it, and with `loose` they are empty,
# so the rendered file does not change.
STRICT_DEFS = """


ROLE_PATHS = $paths  # approvals.enforce: strict. The protected paths that each role may change
ROLE_ACTORS = $actors  # The roles that need a given Actor trailer


def actor_of(sha: str) -> str:
    actors = git("log", "-1", "--format=%(trailers:key=Actor,valueonly)", sha).split()
    if not actors and TRAILERS == "notes":
        note = subprocess.run(["git", "notes", f"--ref={NOTES_REF}", "show", sha],
                              capture_output=True, text=True).stdout
        actors = [line.split(":", 1)[1].strip() for line in note.splitlines()
                  if line.lower().startswith("actor:")]
    return actors[-1].lower() if actors else ""


def actor_failure(sha: str, role: str) -> bool:
    need = ROLE_ACTORS.get(role)
    if not need or actor_of(sha) == need:
        return False
    print(f"K6: commit {sha[:12]} has Role: {role}, which needs Actor: {need}. Add the trailer, or use "
          "the role that fits the commit.")
    return True"""
STRICT_HOOKS = {"strict_actor": "\n        failures += actor_failure(sha, role)",
                "strict_all": " and False",
                "strict_only": " and not covers(ROLE_PATHS.get(role, []), file)"}


def role_values(config: dict[str, Any], classes: dict[str, list[str]], protected: list[str]) -> dict[str, str]:
    """Return the K6 template values. `classes` maps a path class to its protected paths."""
    if enforce(config) != "strict":
        return {"strict_defs": "", "strict_actor": "", "strict_all": "", "strict_only": ""}
    paths, actors = {}, {}
    for name, entry in roles(config).items():
        may = entry["may_change"]
        paths[name.lower()] = list(protected) if "all" in may else sorted({p for c in may for p in classes.get(c, [])})
        if entry["actor"] != "any":
            actors[name.lower()] = entry["actor"]  # K6 lower-cases the Role trailer, so the key is lower case
    defs = Template(STRICT_DEFS).substitute(paths=json.dumps(paths, sort_keys=True),
                                            actors=json.dumps(actors, sort_keys=True))
    return {"strict_defs": defs, **STRICT_HOOKS}


def _step_problems(name: str, entry: Any) -> list[str]:
    where = f"{APPROVALS_KEY}.{name}"
    if name in NOT_CONFIGURABLE:
        return [f"{where} is not configurable. {NOT_CONFIGURABLE[name]}"]
    if name not in APPROVERS:
        return [f"{where} is not a step. Use one of: {', '.join(APPROVERS)}."]
    if not isinstance(entry, dict):
        return [f"{where} must be a mapping with approver and evidence."]
    allowed = (*APPROVERS[name], *(("profile",) if name == "g1" else ()))
    found = [] if entry.get("approver", "human") in allowed else [
        f"{where}.approver must be one of: {', '.join(APPROVERS[name])}."]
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
    if block.get("enforce", "loose") not in ENFORCE:
        found.append(f"{APPROVALS_KEY}.enforce must be one of: {', '.join(ENFORCE)}.")
    for name, entry in block.items():
        found += [] if name == "enforce" else _step_problems(str(name), entry)
    return found + _maintainer_problems(config)


def _maintainer_problems(config: dict[str, Any]) -> list[str]:
    """An agent may commit a protected path only if a role that is not human may change it."""
    if "protected_paths" not in agent_steps(config) or any(
            entry["actor"] != "human" and {"checks", "harness", "instructions"} & set(entry["may_change"])
            for entry in roles(config).values()):
        return []
    return [f"{APPROVALS_KEY}.protected_paths is agent, but no role with actor agent or any "
            "may change a protected path. Add a maintainer role."]


CODEOWNERS_FILES = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


def _owned(file: Path) -> set[str]:
    """Return the patterns that a CODEOWNERS file has rules for, without the slashes at the ends."""
    rules = (line.split() for line in file.read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.lstrip().startswith("#"))
    return {rule[0].strip("/").removesuffix("/**").strip("/") for rule in rules if len(rule) > 1}  # a rule has an owner


def _needs_codeowners(config: dict[str, Any]) -> bool:
    """True if an agent may change a protected path and a person must review the PR on the host."""
    return "protected_paths" in agent_steps(config) and "human_review" in step(config, "protected_paths")["evidence"]


def codeowners_problems(root: Path, config: dict[str, Any]) -> list[str]:
    """With `protected_paths: agent`, a person must review the PR on the host: a CODEOWNERS rule is needed."""
    if not _needs_codeowners(config):
        return []
    found = next((root / name for name in CODEOWNERS_FILES if (root / name).is_file()), None)
    if found is None:
        return [f"{APPROVALS_KEY}.protected_paths is agent, so a person must review the PR on the host. "
                "Add a .github/CODEOWNERS file with a rule for each protected path, and require code owner review."]
    paths = _mapping(config, "paths")
    wanted = [str(item) for key in ("tests", "checks") for item in paths.get(key) or []] + [".cornerstone/"]
    owned = _owned(found)
    return [f"{found.relative_to(root)} has no rule for {item}. Add one, with the owner of the repo."
            for item in wanted if item.strip("/") not in owned]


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
             ("A reviewer in a different session judges the work. The session that built it runs the command and merges."
              if one_yes(config) else "A step is never passed by the role or the session that made the work. "
              "If one item is not true, ask the person."),
             "Run `stone approval <step> --body-file FILE --pr NUMBER`. It tests each item that a command can test.", ""]
    for name in names:
        lines.append(f"- {STEP_NAMES[name]}. Evidence:")
        lines += [f"  - `{item}`: {EVIDENCE[item]}" for item in step(config, name)["evidence"]]
    return lines
