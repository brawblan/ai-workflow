"""K26: report a PR with no tester commit or no reviewer report (D149)."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from stone import evidence_check
from stone.findings import Finding, report

CHECK = "K26"
WAIVER = "waiver (k26)"
DOC_SUFFIX = (".md", ".mdx", ".rst", ".txt")
NO_TRAILERS = ("none", "notes")  # `commits.trailers` values: the commits carry no Role trailer
TRAILER_LINE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*:\s+\S")  # same test as K6 (D156)
FIELD, COMMIT = "\x00", "\x01"  # separators in the `git log` output of `roles`


def _git(root: Path, *args: str) -> str:
    run = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if run.returncode != 0:
        raise RuntimeError(run.stderr.strip() or f"git {args[0]} failed")
    return run.stdout


def is_doc(path: str) -> bool:
    return path.endswith(DOC_SUFFIX) or path.split("/")[0] == "docs"


def changed_files(root: Path, base: str) -> list[str]:
    return [line for line in _git(root, "diff", "--name-only", f"{base}...HEAD").splitlines() if line]


def split_roles(message: str) -> list[str]:
    """Return the Role values of the trailer lines at the end of a message, with blank lines between them.
    git reads only the last paragraph as trailers, so a blank line before Actor or Co-Authored-By hides Role (D156)."""
    found = []
    for line in reversed(message.rstrip().splitlines()):
        if not line.strip():
            continue
        if not TRAILER_LINE.match(line):
            break
        if line.lower().startswith("role:"):
            found.append(line.split(":", 1)[1].strip())
    return found


def roles(root: Path, base: str) -> set[str]:
    """Return the Role trailer values (lower case) of the commits in the PR.
    If git finds no Role in a commit, read the trailer-like lines at the end of its message (D159)."""
    fmt = "%x01%(trailers:key=Role,valueonly)%x00%B"  # git writes the separators; argv cannot hold a NUL
    out = _git(root, "log", "--no-merges", f"--format={fmt}", f"{base}..HEAD")
    found = set()
    for record in out.split(COMMIT)[1:]:
        trailers, _, message = record.partition(FIELD)
        values = trailers.splitlines() or split_roles(message)[:1]  # the last Role line wins, as in K6
        found.update(value.strip().lower() for value in values if value.strip())
    return found


def needs_tester(root: Path, base: str) -> bool:
    """True if the PR changes a file that is not a document."""
    return any(not is_doc(path) for path in changed_files(root, base))


def tester_commit(root: Path, base: str) -> tuple[bool, str]:
    """Return (True, reason) if the PR needs no tester commit or has one."""
    if not needs_tester(root, base):
        return True, "the diff changes only documents"
    if "tester" in roles(root, base):
        return True, "the PR has a commit with Role: tester"
    return False, "the PR changes code and has no commit with Role: tester"


def _section(body: str, name: str) -> str | None:
    lines = body.replace("\r\n", "\n").splitlines()
    found = evidence_check.headings(lines)
    for heading in found:
        if name in heading.name:
            return evidence_check.section_body(lines, heading, found, {name})
    return None


def has_reviewer_report(body: str) -> bool:
    text = _section(body, "review findings")
    return text is not None and not evidence_check.is_empty(text)


def has_waiver(body: str) -> bool:
    """True if a heading with "waiver (K26)" has text under it."""
    lines = body.replace("\r\n", "\n").splitlines()
    found = evidence_check.headings(lines)
    return any(WAIVER in heading.name and not evidence_check.is_empty(
        evidence_check.section_body(lines, heading, found, set())) for heading in found)


def check(root: Path, base: str, body: str, config: dict[str, Any] | None = None) -> list[Finding]:
    """Return a K26 finding for a missing tester commit and for a missing reviewer report."""
    findings = []
    trailers = ((config or {}).get("commits") or {}).get("trailers")
    if trailers not in NO_TRAILERS:
        ok, reason = tester_commit(root, base)
        if not ok:
            findings.append(Finding("git log", 1, CHECK,
                                    f"{reason}. Start the tester role in a new session. It writes the tests "
                                    "and commits them with 'Role: tester'. Or add a 'Waiver (K26)' section to "
                                    "the PR body."))
    if not has_reviewer_report(body):
        findings.append(Finding("<pr-body>", 1, CHECK,
                                "The PR body has no text under 'Review findings'. Start the reviewer role in "
                                "a new session and paste its report there. Or add a 'Waiver (K26)' section."))
    if has_waiver(body):
        findings = [Finding(f.path, f.line, f.check, f.message, "warning") for f in findings]
    return findings


def run(body: str, base: str, mode: str, fmt: str) -> int:
    """Run `stone check-independent`. Return the exit code."""
    try:
        text = sys.stdin.read() if body == "-" else Path(body).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"check-independent: cannot read {body}: {getattr(error, 'strerror', None) or error}")
        return 2
    config_file = Path(".cornerstone/config.yaml")
    config = yaml.safe_load(config_file.read_text(encoding="utf-8")) if config_file.is_file() else {}
    try:
        findings = check(Path("."), base, text, config or {})
    except RuntimeError as error:
        print(f"check-independent: {error}")
        return 2
    blocking = report(findings, fmt, warn_only=mode == "warn")
    if has_waiver(text):
        print("K26: notice: the PR body has a Waiver (K26) section. A human reviews each finding.")
    print(f"K26: {len(findings)} finding(s), mode {mode}.")
    return 1 if blocking else 0
