"""Oracle for K21 (stone check-ready, stone/src/stone/ready_check.py). The pilot of D126.

generate() builds a ticket from a plan: for each field of the profile, a state (filled, empty, or
missing) and a form (a label line in the Definition of Ready, or a heading of its own). It adds
noise that K21 must ignore: decoy labels outside the Definition of Ready section, fake labels in a
fenced block, unknown labels, and labels of other profiles. model() reads only the plan, never the
text, so it is independent of the parser. The field table is from the "Definition of Ready
(default)" table in framework/workflow-model.md, not from ready_check.py.

Run: stone check-oracles (the repo config lists this folder under 'oracles').
"""

from __future__ import annotations

import re
from typing import Any

from stone import ready_check

SEED = 126

# Key: (the name in a finding, the labels that a ticket can use).
FIELDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "problem": ("Problem", ("Problem", "Goal", "Problem or goal", "Why this change")),
    "criteria": ("Acceptance criteria", ("Acceptance criteria",)),
    "non_goals": ("Non-goals", ("Non-goals", "Non goals")),
    "oracle": ("Test oracle", ("Test oracle",)),
    "reproduction": ("Reproduction", ("Reproduction", "Reproduction steps", "Steps to reproduce")),
    "time_box": ("Time box", ("Time box", "Timebox")),
    "personas": ("Personas", ("Personas",)),
}
BUILD = ("problem", "criteria", "non_goals", "oracle")
PROFILES: dict[str, tuple[str, ...]] = {
    "adapter-refresh": BUILD,
    "app-slice": (*BUILD, "personas"),
    "bug-triage": ("problem", "reproduction"),
    "code-audit": ("problem", "time_box"),
    "debugging": ("problem", "reproduction", "personas"),
    "dependency-upgrade": BUILD,
    "full-project": ("problem",),
    "refactor-migration": BUILD,
    "single-ticket": (*BUILD, "personas"),
    "spike": (*BUILD, "time_box"),
}
# Personas can be "none" in these profiles: the change does not affect users.
NONE_ALLOWED = {"single-ticket", "debugging"}

WORDS = ("users", "cannot", "log", "in", "the", "page", "shows", "an", "error", "after", "save",
         "cart", "total", "is", "wrong", "export", "fails", "on", "large", "files")
EMPTY_VALUES = ("", "TBD", "TODO", "N/A", "?", "-", "...", "<describe it>", "none")
EMPTY_BODIES = ((), ("TBD",), ("<!-- fill in -->",), ("| Item |", "| --- |"), ("",))


def _words(rng: Any, low: int = 2, high: int = 6) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(low, high))).capitalize() + "."


def _label(rng: Any, key: str) -> str:
    text = rng.choice(FIELDS[key][1])
    return rng.choice((text, text.lower(), text.upper()))


def _label_line(rng: Any, label: str, value: str) -> str:
    style = rng.choice(("plain", "list", "bold", "bold-list"))
    name = f"**{label}**" if style.startswith("bold") else label
    prefix = rng.choice(("- ", "* ")) if style.endswith("list") else ""
    return f"{prefix}{name}:{' ' + value if value else ''}"


def _noise(rng: Any, profile: str) -> list[str]:
    """Lines after a filled label: K21 adds them to that value."""
    others = [key for key in FIELDS if key not in PROFILES[profile]]
    choices = [lambda: "  " + _words(rng), lambda: "- " + _words(rng), lambda: "",
               lambda: f"Owner: {_words(rng, 1, 2)}"]
    if others:
        choices.append(lambda: f"{FIELDS[rng.choice(others)][1][0]}: {_words(rng)}")
    return [rng.choice(choices)() for _ in range(rng.randint(0, 2))]


def _empty_value(rng: Any, profile: str, key: str) -> str:
    values = [v for v in EMPTY_VALUES if not (v == "none" and key == "personas"
                                              and profile in NONE_ALLOWED)]
    return rng.choice(values)


def _filled_value(rng: Any, profile: str, key: str) -> str:
    if key == "personas" and profile in NONE_ALLOWED and rng.random() < 0.3:
        return rng.choice(("none", "None", "**none**"))
    return _words(rng)


def _decoys(rng: Any, profile: str) -> list[str]:
    """Filled label lines outside the Definition of Ready section. K21 must ignore them."""
    keys = [key for key in PROFILES[profile] if rng.random() < 0.6]
    return [f"{FIELDS[key][1][0]}: {_words(rng)}" for key in keys]


def generate(rng: Any) -> dict[str, Any]:
    """One ticket, its profile, and the plan of each field: (state, line of the finding)."""
    profile = rng.choice(sorted(PROFILES))
    shown = rng.choice((profile, profile.upper(), profile.title()))
    lines = [f"{rng.choice(('Profile', 'profile', 'PROFILE'))}: {shown}", "", "# Ticket", ""]
    section = rng.random() < 0.8
    if section:
        lines += ["## Notes", *_decoys(rng, profile), ""]
    lines += [rng.choice(("## Definition of Ready", "## Definition of ready",
                          "### DEFINITION OF READY"))] if section else []
    if rng.random() < 0.5:  # a fenced block: its lines are not fields or headings
        fake = rng.choice(PROFILES[profile])
        lines += ["```", f"{FIELDS[fake][1][0]}: {_words(rng)}", f"## {FIELDS[fake][1][0]}",
                  _words(rng), "```"]
    keys = list(PROFILES[profile])
    rng.shuffle(keys)
    plan: dict[str, tuple[str, int]] = {}
    as_heading: list[str] = []
    for key in keys:
        state = rng.choice(("filled", "filled", "empty", "missing"))
        if state == "missing":
            plan[key] = ("missing", 1)
        elif rng.random() < 0.25:
            as_heading.append(key)
            plan[key] = (state, 0)  # the heading line is set below
        elif state == "empty":
            lines.append(_label_line(rng, _label(rng, key), _empty_value(rng, profile, key)))
            plan[key] = ("empty", len(lines))
        elif rng.random() < 0.3:  # the value starts on the next line
            lines.append(_label_line(rng, _label(rng, key), ""))
            plan[key] = ("filled", len(lines))
            # Not _filled_value: K21 reads "1. none" on its own line as empty, and the
            # Personas "none" rule does not say if a list item counts. The owner decides.
            lines += [f"1. {_words(rng)}", *_noise(rng, profile)]
        else:
            lines.append(_label_line(rng, _label(rng, key), _filled_value(rng, profile, key)))
            plan[key] = ("filled", len(lines))
            lines += _noise(rng, profile)
    for key in as_heading:
        lines += ["", f"## {_label(rng, key)}"]
        plan[key] = (plan[key][0], len(lines))
        if plan[key][0] == "empty":
            lines += list(rng.choice(EMPTY_BODIES))
        else:
            lines += [_filled_value(rng, profile, key), _words(rng)]
    if section:
        lines += ["", "## Out of scope", *_decoys(rng, profile)]
    return {"profile": profile, "plan": plan, "text": "\n".join(lines) + "\n"}


def model(case: dict[str, Any]) -> tuple[str, list[tuple[str, str, int]]]:
    """The profile, and one finding (kind, field, line) for each missing or empty field, in the
    order of the table."""
    found = []
    for key in PROFILES[case["profile"]]:
        state, line = case["plan"][key]
        if state != "filled":
            found.append((state, FIELDS[key][0], line))
    return case["profile"], found


FINDING = re.compile(r"no '(?P<missing>[^']+)' field|'(?P<empty>[^']+)' field is empty")


def code_under_test(case: dict[str, Any]) -> tuple[str | None, list[tuple[str, str, int]]]:
    text = case["text"]
    profile = ready_check.find_profile(text)
    result = []
    for finding in ready_check.check_text(text, "ticket.md", profile):
        match = FINDING.search(finding.message)
        if finding.check != "K21" or not match:
            result.append(("unknown", finding.message, finding.line))
            continue
        kind = "missing" if match.group("missing") else "empty"
        result.append((kind, match.group(kind), finding.line))
    return profile, result


# Planted faults. Each is a small, likely mistake in ready_check.py.

def _empty_without_placeholder(value: str, field: Any) -> bool:
    text = value.strip().strip("*_`.: ").lower()
    if field.allow_none and text == "none":
        return False
    return ready_check.is_empty(value) or text in ready_check.VAGUE


_ORIGINAL_SCOPE = ready_check._scope


def _scope_off_by_one(lines: list[str]) -> tuple[list[str], int]:
    body, offset = _ORIGINAL_SCOPE(lines)
    return body, offset + 1 if offset else offset


_STRICT_PERSONAS = {**ready_check.PROFILE_FIELDS,
                    "single-ticket": (*ready_check.PROFILE_FIELDS["single-ticket"][:-1],
                                      ready_check.PERSONAS)}

FAULTS = {
    "question-mark-is-a-value": ("stone.ready_check.VAGUE", {"none"}),
    "placeholder-is-a-value": ("stone.ready_check._empty", _empty_without_placeholder),
    "list-labels-missed": ("stone.ready_check.FIELD_LINE", re.compile(
        r"^\s*(?:\*\*|__)?([A-Za-z][A-Za-z -]*?)(?:\*\*|__)?\s*:(.*)$")),
    "bold-labels-missed": ("stone.ready_check.FIELD_LINE", re.compile(
        r"^\s*(?:[-*+]\s+)?([A-Za-z][A-Za-z -]*?)\s*:(.*)$")),
    "fences-not-skipped": ("stone.ready_check.FENCE", re.compile(r"(?!)")),
    "section-not-scoped": ("stone.ready_check._scope", lambda lines: (lines, 0)),
    "line-off-by-one": ("stone.ready_check._scope", _scope_off_by_one),
    "headings-ignored": ("stone.ready_check._heading_values", lambda lines, known: {}),
    "profile-case-sensitive": ("stone.ready_check.PROFILE_LINE", re.compile(
        r"^\s*Profile:\s*([a-z0-9-]+)\s*$", re.M)),
    "personas-none-refused": ("stone.ready_check.PROFILE_FIELDS", _STRICT_PERSONAS),
}
