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
SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}")


class TestsError(Exception):
    """The check cannot run."""


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `testing` key."""
    if config.get(KEY) in (None, "default", OFF):
        return []
    return [f"The {KEY} value is not valid. Use none or default."]


def active(root: Path, config: dict[str, Any]) -> bool:
    """True if the repo has a testing strategy and the check is on."""
    return config.get(KEY) != OFF and (root / STRATEGY).is_file()


def approved(text: str) -> bool:
    """True if the front matter has `approved:` with a date."""
    try:
        meta = split_frontmatter(text)[0]
    except yaml.YAMLError as error:
        raise TestsError(f"{STRATEGY}: the front matter is not valid YAML: {error}") from None
    except ValueError:  # an unquoted date that does not exist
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
    """Return (line number, cells) for each table row under 'Required behavior', without the header."""
    found: list[tuple[int, list[str]]] = []
    inside = False
    for number, line in enumerate(text.splitlines(), 1):
        heading = HEADING.match(line)
        if heading:
            inside = heading["name"].lower() == "required behavior"
        elif inside and line.lstrip().startswith("|") and not SEPARATOR.match(line):
            found.append((number, [cell.strip() for cell in line.strip().strip("|").split("|")]))
    return found[1:]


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


def delta_ids(root: Path, base: str) -> dict[str, str]:
    """Return the ID and delta file of each requirement that a changed spec delta adds or changes."""
    changed = set(_git(root, "diff", "--name-only", "-z", f"{base}...HEAD").split("\0"))
    found = {}
    try:
        deltas = specs.plan_files(root, specs.DELTA_SUFFIX)
    except specs.SpecError as error:
        raise TestsError(str(error)) from None
    for path in deltas:
        name = path.relative_to(root.resolve()).as_posix()
        if name in changed:
            found.update({change.id: name for change in specs.parse_delta(path).changes
                          if change.op != "REMOVED"})
    return found


def _covers(root: Path, patterns: list[str]) -> Any:
    """Return a test for 'this file is in paths.tests'. Use the rendered match module if the repo has one (D62)."""
    if (root / specialists.MATCH_MODULE).is_file():
        try:
            covers = specialists.path_matcher(root)
        except specialists.SpecialistError as error:
            raise TestsError(str(error)) from None
        return lambda name: covers(patterns, name)
    if any(char in pattern for pattern in patterns for char in "*?["):
        raise TestsError(f"{specialists.MATCH_MODULE} is missing, and paths.tests has a glob. Run stone render.")
    folders = [pattern.rstrip("/") for pattern in patterns]
    return lambda name: any(name == folder or name.startswith(folder + "/") for folder in folders)


def test_text(root: Path, config: dict[str, Any]) -> str:
    """Return the text of each tracked file under paths.tests."""
    patterns = (config.get("paths") or {}).get("tests") or []
    patterns = [patterns] if isinstance(patterns, str) else [str(item) for item in patterns]
    if not patterns:
        raise TestsError(f"{CONFIG}: paths.tests is not set, so the check cannot find the tests.")
    inside = _covers(root, patterns)
    files = [root / name for name in _git(root, "ls-files", "-z").split("\0") if name and inside(name)]
    return "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in files if path.is_file())


def named(req: str, text: str) -> bool:
    """True if a test names the ID: `export.R1` is `export_r1`, at the start of a word or after `test_`."""
    token = re.escape(req.lower().replace(".", "_").replace("-", "_"))
    return re.search(rf"(?:(?<![a-z0-9_])|(?<=test_)){token}(?![0-9])", text, re.I) is not None


def _was_approved(root: Path, base: str) -> bool:
    if not _git(root, "ls-tree", "--name-only", base, "--", STRATEGY).strip():
        return False
    return approved(_git(root, "show", f"{base}:{STRATEGY}"))


def check(root: Path, config: dict[str, Any], base: str | None) -> tuple[list[Finding], str]:
    """Return the findings, and a notice that says why the check did not run."""
    path = root / STRATEGY
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if not approved(text):
        if base and _was_approved(root, base):
            return [_form(1, f"{base} has an approved strategy, and this change removes it or its "
                             "approval. Put it back, or ask the person.")], ""
        why = "has no 'approved' date" if text else "does not exist"
        return [], f"{STRATEGY} {why}. The check starts after the person approves the strategy."
    ids, findings = strategy_ids(text)
    wanted = {req: (STRATEGY, line) for req, line in ids.items()}
    for req, name in (delta_ids(root, base) if base else {}).items():
        wanted.setdefault(req, (name, 1))
    tests = test_text(root, config)
    findings += [Finding(where, line, CHECK,
                         f"no test names {req}. Write a test with "
                         f"'{req.lower().replace('.', '_').replace('-', '_')}' in its name, under paths.tests.")
                 for req, (where, line) in wanted.items() if not named(req, tests)]
    return findings, ""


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
