"""K27: report a required behavior of the testing strategy that no test names (D163)."""

from __future__ import annotations

import datetime as dt
import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

from stone import specialists, specs
from stone.findings import Finding, report
from stone.markdown import split_frontmatter

CHECK = "K27"
KEY = "testing"
OFF = "none"
STRATEGY = "docs/testing-strategy.md"
CONFIG = Path(".cornerstone/config.yaml")
TYPES = ("unit", "end-to-end", "property", "differential", "eval")
ID = re.compile(r"^[a-z][a-z0-9-]*\.R[1-9]\d*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HEADING = re.compile(r"^#{1,2}\s+(?P<name>.*?)\s*#*\s*$")
SEPARATOR = re.compile(r"^\s*\|[\s:|-]*-[\s:|-]*$")  # the delimiter row of a table


class TestsError(Exception):
    """The check cannot run."""


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `testing` key."""
    if config.get(KEY) in (None, "default", OFF):
        return []
    return [f"The {KEY} value is not valid. Use none or default."]


def active(root: Path, config: dict[str, Any], changed: list[str]) -> bool:
    """True if the check is on, and the repo has a testing strategy or the change removes it."""
    return config.get(KEY) != OFF and ((root / STRATEGY).is_file() or STRATEGY in changed)


def approved(text: str) -> bool:
    """True if the front matter has `approved:` with a date."""
    try:
        meta = split_frontmatter(text)[0]
    except (yaml.YAMLError, ValueError):  # not valid YAML, or an unquoted date that does not exist
        return False
    value = meta.get("approved") if isinstance(meta, dict) else None
    if isinstance(value, dt.date):
        return True
    if not isinstance(value, str) or not DATE.match(value):
        return False
    try:
        return bool(dt.date.fromisoformat(value))
    except ValueError:
        return False


def rows(text: str) -> list[tuple[int, list[str]]]:
    """Return (line number, cells) for each table row under 'Required behavior', without the header rows."""
    lines = text.splitlines()
    found: list[tuple[int, list[str]]] = []
    inside, fence = False, ""
    for number, line in enumerate(lines, 1):
        was, fence = fence, specs.fence_step(line, fence)
        if was or fence:
            continue
        if heading := HEADING.match(line):
            inside = heading["name"].lower() == "required behavior"
        elif inside and _is_row(line) and not (number < len(lines) and SEPARATOR.match(lines[number])):
            found.append((number, [cell.strip() for cell in line.strip().strip("|").split("|")]))
    return found


def _is_row(line: str) -> bool:
    """True for a table row. A row just before a separator is a header, and the caller drops it."""
    return line.lstrip().startswith("|") and not SEPARATOR.match(line)


def strategy_ids(text: str) -> tuple[dict[str, int], list[Finding]]:
    """Return the IDs of the strategy with their line numbers, and the findings of its form."""
    ids: dict[str, int] = {}
    findings = []
    table = rows(text)
    for number, cells in table:
        req, kind = cells[0].strip("`"), cells[-1].strip("`")
        if not ID.match(req):
            findings.append(_form(number, f"'{req}' is not an ID. Use <capability>.R<n>."))
            continue
        if len(cells) < 3 or kind not in TYPES:
            findings.append(_form(number, f"{req} has the test type '{kind}'. Use one of {', '.join(TYPES)}."))
        if req in ids:
            findings.append(_form(number, f"{req} is in two rows. Use each ID one time."))
        ids.setdefault(req, number)
    if not table:
        findings.append(_form(1, "no row under 'Required behavior'. Add the behaviors to prove."))
    return ids, findings


def _form(line: int, message: str) -> Finding:
    return Finding(STRATEGY, line, CHECK, message)


def _git(root: Path, *args: str) -> str:
    run = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if run.returncode != 0:
        raise TestsError(run.stderr.strip() or f"git {args[0]} failed")
    return run.stdout


def deltas_of(root: Path, base: str) -> list[specs.Delta]:
    """Return the spec deltas that the change since the merge base adds or changes."""
    changed = set(_git(root, "diff", "--name-only", "-z", f"{base}...HEAD").split("\0"))
    try:
        paths = specs.plan_files(root, specs.DELTA_SUFFIX)
    except specs.SpecError as error:
        raise TestsError(str(error)) from None
    return [specs.parse_delta(path) for path in paths
            if path.relative_to(root.resolve()).as_posix() in changed]


def delta_ids(root: Path, deltas: list[specs.Delta]) -> tuple[dict[str, tuple[str, int]], list[Finding]]:
    """Return the requirements that the deltas add or change, and a finding for each format error.
    A requirement with a format error would else be skipped with no message."""
    found, findings = {}, []
    for delta in deltas:
        name = delta.path.relative_to(root.resolve()).as_posix()
        findings += [Finding(name, line, CHECK, message) for line, message in delta.errors]
        found.update({change.id: (name, change.line) for change in delta.changes if change.op != "REMOVED"})
    return found, findings


def _covers(root: Path, patterns: list[str]) -> Any:
    """Return a test for 'this file is in paths.tests'. Use the rendered match module if the repo has one (D62)."""
    if (root / specialists.MATCH_MODULE).is_file():
        try:
            covers = specialists.path_matcher(root)
            covers(patterns, "")  # compile each glob now, so a bad one stops the check here
        except (specialists.SpecialistError, ValueError) as error:
            raise TestsError(f"{CONFIG}: paths.tests: {error}") from None
        return lambda name: covers(patterns, name)
    if any(char in pattern for pattern in patterns for char in "*?["):
        raise TestsError(f"{specialists.MATCH_MODULE} is missing, and paths.tests has a glob. Run stone render.")
    folders = [pattern.rstrip("/") for pattern in patterns]
    return lambda name: any(name == folder or name.startswith(folder + "/") for folder in folders)


def test_patterns(config: dict[str, Any]) -> list[str]:
    value = (config.get("paths") or {}).get("tests") or []
    patterns = [value] if isinstance(value, str) else [str(item) for item in value]
    if not patterns:
        raise TestsError(f"{CONFIG}: paths.tests is not set, so the check cannot find the tests.")
    return patterns


def test_text(root: Path, config: dict[str, Any]) -> str:
    """Return the text of each tracked file under paths.tests."""
    inside = _covers(root, test_patterns(config))
    tracked = _git(root, "ls-files", "-z").split("\0")
    files = (root / name for name in tracked if name and inside(name))
    return "\n".join(map(_read, filter(Path.is_file, files)))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def token_of(req: str) -> str:
    """Return the name of an ID in a test: `user-export.R1` is `user_export_r1`."""
    return req.lower().replace(".", "_").replace("-", "_")


def named(req: str, text: str) -> bool:
    """True if a test names the ID: at the start of a word, or after a `test_` that starts a word."""
    token = re.escape(token_of(req))
    return re.search(rf"(?<![a-z0-9_])(?:test_)?{token}(?![0-9])", text, re.I) is not None


def _was_approved(root: Path, base: str) -> bool:
    """True if the strategy is approved at the merge base of `base` and HEAD."""
    fork = _git(root, "merge-base", base, "HEAD").strip()
    if not _git(root, "ls-tree", "--name-only", fork, "--", STRATEGY).strip():
        return False
    return approved(_git(root, "show", f"{fork}:{STRATEGY}"))


def _unapproved(root: Path, base: str | None, text: str) -> tuple[list[Finding], str]:
    """Return the result for a strategy that is not approved: a finding if the change took the approval away."""
    if base and _was_approved(root, base):
        return [_form(1, f"{base} has an approved strategy, and this change removes it or its "
                         "approval. Put it back, or ask the person.")], ""
    why = "has no 'approved' date" if text else "does not exist"
    return [], f"{STRATEGY} {why}. The check starts after the person approves the strategy."


def check(root: Path, config: dict[str, Any], base: str | None) -> tuple[list[Finding], str]:
    """Return the findings, and a notice that says why the check did not run."""
    path = root / STRATEGY
    text = _read(path) if path.is_file() else ""
    if not approved(text):
        return _unapproved(root, base, text)
    ids, findings = strategy_ids(text)
    changed, errors = delta_ids(root, deltas_of(root, base) if base else [])
    wanted = {**changed, **{req: (STRATEGY, line) for req, line in ids.items()}}
    return findings + errors + _missing(wanted, test_text(root, config)), ""


def _missing(wanted: dict[str, tuple[str, int]], tests: str) -> list[Finding]:
    return [Finding(where, line, CHECK, f"no test names {req}. Write a test with '{token_of(req)}' "
                                        "in its name, under paths.tests.")
            for req, (where, line) in wanted.items() if not named(req, tests)]


def _config(root: Path) -> dict[str, Any]:
    path = root / CONFIG
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, yaml.YAMLError) as error:
        raise TestsError(f"{CONFIG}: cannot read the file: {error}") from None
    config = config if isinstance(config, dict) else {}
    if found := problems(config):
        raise TestsError(f"{CONFIG}: {found[0]}")
    return config


def run(root: Path, base: str | None, fmt: str) -> int:
    """Run `stone check-tests`. Return the exit code."""
    try:
        config = _config(root)
        if config.get(KEY) == OFF:
            print(f"K27: notice: the '{KEY}' key is {OFF}. The check is off.")
            return 0
        if base:
            _git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
        findings, notice = check(root, config, base)
    except TestsError as error:
        print(f"check-tests: {error}")
        return 2
    blocking = report(findings, fmt, warn_only=False)
    if notice:
        print(f"K27: notice: {notice}")
    print(f"K27: {len(findings)} finding(s).")
    return 1 if blocking else 0
