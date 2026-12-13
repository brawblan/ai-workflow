"""`stone approval <step>`: test the evidence of a step that an agent may pass (D138)."""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone import approvals, evidence_check, gate, independent_check

CHECKS = Path(".cornerstone/checks")
LIB = Path(".cornerstone/lib/path_match.py")
HIGH_FINDING = re.compile(r"\b(?:severity|sev)\W{0,3}high\b|\bhigh[- ]severity\b|\[high\]", re.I)
NEGATION = re.compile(r"\b(?:no|not|none|without|zero)\b", re.I)
LEVEL = re.compile(r"\b(high|medium|low)\b", re.I)


@dataclass(frozen=True)
class Context:
    """What an evidence test can read."""

    root: Path
    config: dict[str, Any]
    base: str
    body: str
    pr: str | None


Result = tuple[bool, str]


def _section(body: str, name: str) -> str | None:
    """Return the text under the heading `name` of the PR body, or None if there is no such heading."""
    lines = body.splitlines()
    found = evidence_check.headings(lines)
    required = {name}
    for heading in found:
        if name in heading.name:
            return evidence_check.section_body(lines, heading, found, required)
    return None


def _gh(context: Context, *args: str) -> Any:
    out = subprocess.run(["gh", "pr", *args, str(context.pr)], cwd=context.root, check=True,
                         capture_output=True, text=True).stdout
    return json.loads(out)


def _needs_pr(context: Context) -> Result | None:
    return None if context.pr else (False, "give the PR with --pr, because this item reads the host")


def checks_pass(context: Context) -> Result:
    if (missing := _needs_pr(context)):
        return missing
    buckets = [row["bucket"] for row in _gh(context, "checks", "--json", "bucket")]
    bad = [name for name in buckets if name not in ("pass", "skipping")]
    return (not bad and bool(buckets), f"{len(buckets)} check(s), {len(bad)} not passed")


def human_review(context: Context) -> Result:
    if (missing := _needs_pr(context)):
        return missing
    view = _gh(context, "view", "--json", "reviews,author")
    author = view["author"]["login"]
    people = {row["author"]["login"] for row in view["reviews"] if row["state"] == "APPROVED"
              and row["author"]["login"] != author and not row["author"]["login"].endswith("[bot]")}
    return (bool(people), f"approved by {', '.join(sorted(people))}" if people else "no approval from a person "
            "other than the author")


def reviewer_report(context: Context) -> Result:
    text = _section(context.body, "review findings")
    if text is None or evidence_check.is_empty(text):
        return False, "the PR body has no text under 'Review findings'"
    if any(HIGH_FINDING.search(line) and not NEGATION.search(line) for line in text.splitlines()):
        return False, "'Review findings' has a finding of severity high"
    return True, "'Review findings' has text and no finding of severity high. Who reviewed is not tested"


def tester_commit(context: Context) -> Result:
    return independent_check.tester_commit(context.root, context.base)


def confidence_high(context: Context) -> Result:
    text = _section(context.body, "confidence") or ""
    level = LEVEL.search(text)
    return (bool(level) and level.group(1).lower() == "high",
            f"the PR body says confidence {level.group(1).lower() if level else 'nothing'}")


def no_waiver(context: Context) -> Result:
    lines = context.body.splitlines()
    named = [heading.name for heading in evidence_check.headings(lines) if "waiver" in heading.name]
    return not named, f"waiver heading: {named[0]}" if named else "no waiver heading"


def _diff_files(context: Context) -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", f"{context.base}...HEAD"], cwd=context.root,
                         check=True, capture_output=True, text=True).stdout
    return out.splitlines()


def no_protected_path(context: Context) -> Result:
    script, lib = context.root / CHECKS / "protected_paths.py", context.root / LIB
    if not script.is_file() or not lib.is_file():
        return False, "the K6 check is not rendered. Run stone render"
    match = re.search(r"^PROTECTED = (\[.*\])", script.read_text(encoding="utf-8"), re.M)
    spec = importlib.util.spec_from_file_location("path_match", lib)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    hits = [name for name in _diff_files(context) if module.covers(ast.literal_eval(match.group(1)), name)]
    return not hits, f"the diff changes {', '.join(hits)}" if hits else "the diff changes no protected path"


def under_size_limit(context: Context) -> Result:
    """Run K7 with no body, so that a waiver does not help."""
    script = context.root / CHECKS / "change_size.py"
    if not script.is_file():
        return False, "the K7 check is not rendered. Run stone render"
    run = subprocess.run([sys.executable, str(script), context.base, "--body", "-", "--mode", "block"],
                         cwd=context.root, input="", capture_output=True, text=True)
    return run.returncode == 0, (run.stdout.strip().splitlines() or ["K7 ran"])[-1]


TESTS: dict[str, Callable[[Context], Result]] = {
    "checks_pass": checks_pass, "reviewer_report": reviewer_report, "tester_commit": tester_commit,
    "confidence_high": confidence_high,
    "human_review": human_review, "no_protected_path": no_protected_path, "no_waiver": no_waiver,
    "under_size_limit": under_size_limit,
}


def evaluate(context: Context, step: str) -> tuple[list[tuple[str, bool, str]], str]:
    """Return the result of each evidence item of the step, and a note if no agent may pass it."""
    chosen = approvals.step(context.config, step)
    if chosen["approver"] != "agent":
        return [], f"{step} has approver {chosen['approver']}. A person passes it. Ask the person."
    rows = []
    for item in chosen["evidence"]:
        ok, text = TESTS[item](context)
        rows.append((item, ok, text))
    return rows, ""


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="stone approval", allow_abbrev=False)
    parser.add_argument("step", choices=sorted(approvals.APPROVERS))
    parser.add_argument("--body-file", "-F", type=Path, help="The PR body file. Default: an empty body.")
    parser.add_argument("--pr", help="The PR number or URL. Needed for checks_pass and human_review.")
    parser.add_argument("--base", "-B", help="The base branch. Default: the integration branch.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    args = parser.parse_args(argv)
    config = gate.load_config(args.root)
    body = args.body_file.read_text(encoding="utf-8") if args.body_file else ""
    context = Context(args.root, config, args.base or gate.default_base(config), body, args.pr)
    rows, note = evaluate(context, args.step)
    if note:
        print(note)
        return 1
    for item, ok, text in rows:
        print(f"{'ok  ' if ok else 'FAIL'} {item}: {text}")
    failed = sum(not ok for _, ok, _ in rows)
    print(f"{args.step}: {failed} item(s) failed. " + ("An agent may not pass it." if failed else "An agent may pass it."))
    return 1 if failed else 0
