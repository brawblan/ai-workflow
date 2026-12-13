"""`stone check-host`: read the settings of the git host that the gates need (D144).

It calls `gh api` through one runner, so a test can give fake answers. It only reads. It reports each
setting that is missing, and it prints how to fix it. By default a missing setting is a warning and the exit
code is 0. With `--strict`, a missing setting is a failure with exit code 1 (checks rule 3).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from stone import approvals, gate, release
from stone.release_publish import Check, Runner, make_runner, repo_of

G3_CONTEXT = "checks"  # the job of .github/workflows/cornerstone-checks.yml (G3)
TAG_COVERS = {"refs/tags/v*", "refs/tags/*", "~ALL"}
FIXED_RULES = {"update", "deletion", "non_fast_forward"}
ADAPTER_DOC = "framework/adapters/claude-code.md (Protect the release tags)"


@dataclass
class Protection:
    """What the host enforces on one branch, from branch protection and from the rulesets."""

    found: bool = False
    contexts: set[str] = field(default_factory=set)
    review: bool = False
    code_owner_review: bool = False


def _legacy(data: dict[str, Any], into: Protection) -> None:
    """Add the fields of a branch protection answer to `into`."""
    into.found = True
    checks = data.get("required_status_checks") or {}
    into.contexts |= set(checks.get("contexts") or []) | {item.get("context", "") for item in checks.get("checks") or []}
    reviews = data.get("required_pull_request_reviews")
    if reviews:
        into.review = True
        into.code_owner_review |= bool(reviews.get("require_code_owner_reviews"))


def _rule(rule: dict[str, Any], into: Protection) -> None:
    """Add the fields of one ruleset rule (from `rules/branches/<branch>`) to `into`."""
    params = rule.get("parameters") or {}
    if rule.get("type") == "required_status_checks":
        into.contexts |= {item.get("context", "") for item in params.get("required_status_checks") or []}
    if rule.get("type") == "pull_request":
        into.review = True
        into.code_owner_review |= bool(params.get("require_code_owner_review"))
    if rule.get("type") in {"pull_request", "required_status_checks", "non_fast_forward", "deletion"}:
        into.found = True


def read_protection(run: Runner, repo: str, branch: str) -> Protection:
    """Return what branch protection and the active rulesets enforce on the branch. A failed call counts as nothing."""
    result = Protection()
    code, text = run(["gh", "api", f"repos/{repo}/branches/{branch}/protection"])
    if code == 0:
        _legacy(json.loads(text), result)
    code, text = run(["gh", "api", f"repos/{repo}/rules/branches/{branch}"])
    if code == 0:
        for rule in json.loads(text):
            _rule(rule, result)
    return result


def branch_checks(branch: str, found: Protection, owners: bool) -> list[Check]:
    """Return the checks for one branch: it is protected, G3 is required, and a review is required (G4)."""
    where = "Settings > Branches (or Rules) of the repo"
    checks = [Check(f"{branch}: branch protection or a ruleset applies", found.found,
                    f"Protect `{branch}` in {where}. Require a PR, and block deletion and force pushes.")]
    checks.append(Check(f"{branch}: required status check `{G3_CONTEXT}` (G3)", G3_CONTEXT in found.contexts,
                        f"Add `{G3_CONTEXT}` to the required status checks of `{branch}` in {where}."))
    if owners:
        checks.append(Check(f"{branch}: code owner review is required (G4)", found.code_owner_review,
                            f"Turn on `Require review from Code Owners` for `{branch}` in {where}."))
    else:
        checks.append(Check(f"{branch}: a PR review is required (G4)", found.review,
                            f"Turn on `Require a pull request before merging` for `{branch}` in {where}."))
    return checks


def _tag_rulesets(run: Runner, repo: str) -> list[dict[str, Any]]:
    """Return the detail of each active tag ruleset. A failed call gives an empty list."""
    code, text = run(["gh", "api", f"repos/{repo}/rulesets"])
    if code != 0:
        return []
    found = []
    for item in json.loads(text):
        if item.get("target") != "tag" or item.get("enforcement") != "active":
            continue
        code, detail = run(["gh", "api", f"repos/{repo}/rulesets/{item.get('id')}"])
        if code == 0:
            found.append(json.loads(detail))
    return found


def _covers_tags(ruleset: dict[str, Any]) -> bool:
    """Return True if the ruleset includes the `v*` tags."""
    include = ((ruleset.get("conditions") or {}).get("ref_name") or {}).get("include") or []
    return bool(TAG_COVERS & set(include))


def _kinds(ruleset: dict[str, Any]) -> set[str]:
    return {str(rule.get("type")) for rule in ruleset.get("rules") or []}


def tag_checks(run: Runner, repo: str) -> list[Check]:
    """Return the checks of the `v*` tag rules (D94): fixed for everyone, and created by an admin only."""
    rulesets = [item for item in _tag_rulesets(run, repo) if _covers_tags(item)]
    fixed = any(FIXED_RULES <= _kinds(item) and not item.get("bypass_actors") for item in rulesets)
    create = any("creation" in _kinds(item) for item in rulesets)
    fix = f"The owner sets up the two tag rulesets once. The commands are in {ADAPTER_DOC}."
    return [Check("tag rule: no update or deletion of a `v*` tag, no bypass", fixed, fix),
            Check("tag rule: only an admin creates a `v*` tag", create, fix)]


def codeowners_checks(root: Path, config: dict[str, Any]) -> tuple[list[Check], bool]:
    """Return the checks of the CODEOWNERS file, and whether the repo has one."""
    found = next((root / name for name in approvals.CODEOWNERS_FILES if (root / name).is_file()), None)
    fix = ("Add a .github/CODEOWNERS file with a rule for each protected path and `.cornerstone/`, "
           "with the owner of the repo.")
    if found is None:
        return [Check("CODEOWNERS file exists", False, fix)], False
    paths = config.get("paths") or {}
    wanted = [str(item) for key in ("tests", "checks") for item in paths.get(key) or []] + [".cornerstone/"]
    owned = approvals._owned(found)
    missing = [item for item in wanted if item.strip("/") not in owned]
    return [Check("CODEOWNERS file exists", True),
            Check(f"CODEOWNERS has a rule for each protected path ({found.relative_to(root)})", not missing,
                  f"Add a rule for {', '.join(missing)}, with the owner of the repo.")], True


def run_checks(root: Path, config: dict[str, Any], run: Runner) -> list[Check]:
    """Return all the checks. Raise ReleaseError if `gh` cannot name the repo."""
    repo = repo_of(run)
    branches = config.get("branches") or {}
    names = list(dict.fromkeys(str(name) for name in (branches.get("main") or "main", branches.get("integration")) if name))
    owner_checks, has_owners = codeowners_checks(root, config)
    checks: list[Check] = []
    for name in names:
        checks += branch_checks(name, read_protection(run, repo, name), has_owners)
    return checks + tag_checks(run, repo) + owner_checks


def report(checks: list[Check], strict: bool) -> int:
    """Print each check. Return 1 if a check failed in strict mode, else 0."""
    bad = [check for check in checks if not check.ok]
    for check in checks:
        print(f"{'ok  ' if check.ok else 'FAIL' if strict else 'WARN'} {check.name}")
        if not check.ok:
            print(f"     fix: {check.fix}")
    print(f"stone check-host: {len(checks) - len(bad)} ok, {len(bad)} {'failure' if strict else 'warning'}(s). "
          "It changed nothing on the host.")
    return 1 if strict and bad else 0


def check_host(root: Path, strict: bool, runner: Runner | None = None) -> int:
    """Read the host settings and report them."""
    return report(run_checks(root, gate.load_config(root), runner or make_runner(root)), strict)


def add_parser(commands: Any) -> None:
    """Add the check-host command to the subparsers of the CLI."""
    cli = commands.add_parser("check-host", help="Read the branch rules, required checks, tag rules, and "
                                                 "CODEOWNERS file on the git host. It changes nothing (D144).")
    cli.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    cli.add_argument("--strict", action="store_true", help="Exit with 1 if a setting is missing. Default: warn only.")


def main(args: argparse.Namespace) -> int:
    try:
        return check_host(args.root, args.strict)
    except (gate.GateError, release.ReleaseError) as error:
        print(f"stone check-host: {error}", file=sys.stderr)
        return 2
