"""`stone deliver`: the git steps before and after a PR (D148).

`prepare` finds the base branch, counts how far the branch is behind it, lists the changed files, and
says which `Profile:` line the PR body needs. It can create the branch and rebase it. `wrap` reads the
PR checks and fast-forwards the local base branch. `stone pr-create` opens the PR between the two.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone import gate

BRANCH_NAME = re.compile(r"^(feature|fix|chore)/[a-z0-9][a-z0-9._-]*$")
CONVENTION = "Name a branch feature/<slug>, fix/<slug>, or chore/<slug>."


class DeliverError(Exception):
    """An input is not valid, or git failed. The command stopped."""


@dataclass(frozen=True)
class Report:
    """The facts that `prepare` prints."""

    base: str
    branch: str
    behind: int
    ahead: int
    files: list[str]


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run git in the repo. If check is true, raise DeliverError on a non-zero exit."""
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and done.returncode != 0:
        message = (done.stderr or done.stdout).strip()
        raise DeliverError(f"git {' '.join(args)}: {message}")
    return done


def config_of(root: Path) -> dict[str, Any]:
    """Return the repo config, or an empty map if the repo has none."""
    try:
        return gate.load_config(root)
    except gate.GateError:
        return {}


def find_base(root: Path, config: dict[str, Any], base: str | None) -> str:
    """Return the integration branch, without the `origin/` prefix."""
    if base:
        return base.removeprefix("origin/")
    if config:
        return gate.default_base(config).removeprefix("origin/")
    head = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
    if head.returncode == 0 and head.stdout.strip():
        return head.stdout.strip().removeprefix("origin/")
    raise DeliverError("cannot find the base branch. Give --base, or run stone render first.")


def profile_line(config: dict[str, Any]) -> str:
    """Return the advice about the `Profile:` line of the PR body."""
    profiles = config.get("profiles") or []
    if not config:
        return "No .cornerstone/config.yaml. The PR body needs no Profile line."
    if len(profiles) == 1:
        return f"Profile: {profiles[0]}"
    if profiles:
        return f"Ask which profile applies. The config lists: {', '.join(profiles)}."
    return "The config lists no profile. The PR body needs no Profile line."


def status_files(root: Path) -> list[str]:
    """Return the `git status --short` lines."""
    return [line for line in git(root, "status", "--short").stdout.splitlines() if line.strip()]


def current_branch(root: Path) -> str:
    return git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def counts(root: Path, base: str) -> tuple[int, int]:
    """Return (behind, ahead) of HEAD against origin/<base>."""
    out = git(root, "rev-list", "--left-right", "--count", f"origin/{base}...HEAD").stdout.split()
    return int(out[0]), int(out[1])


def create_branch(root: Path, name: str) -> None:
    """Create the branch from HEAD and switch to it. Stop if the name breaks the convention."""
    if not BRANCH_NAME.match(name):
        raise DeliverError(f"'{name}' is not a valid branch name. {CONVENTION}")
    if git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}", check=False).returncode == 0:
        raise DeliverError(f"the branch {name} exists. Switch to it, or give a new name.")
    git(root, "checkout", "-b", name)


def rebase(root: Path, base: str, branch: str) -> str | None:
    """Rebase on origin/<base>. Return why it stopped, or None. A failed rebase is aborted."""
    if git(root, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        return "a tracked file has a change that is not committed. Commit it, then rebase."
    pushed = git(root, "ls-remote", "--exit-code", "--heads", "origin", branch, check=False)
    if pushed.returncode == 0:
        return f"origin has the branch {branch}. Do not rewrite a pushed branch."
    done = git(root, "rebase", f"origin/{base}", check=False)
    if done.returncode == 0:
        return None
    files = git(root, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
    git(root, "rebase", "--abort", check=False)
    return "the rebase has a conflict in: " + (", ".join(files) or "(unknown)") + ". The rebase was aborted."


def print_report(report: Report, config: dict[str, Any]) -> None:
    print(f"Base: {report.base}")
    print(f"Branch: {report.branch}")
    print(f"Behind origin/{report.base}: {report.behind}. Ahead: {report.ahead}.")
    if not BRANCH_NAME.match(report.branch):
        print(f"Branch name: does not match the convention. {CONVENTION}")
    print(f"Changed files: {len(report.files)}")
    for line in report.files:
        print(f"  {line}")
    print(profile_line(config))


def prepare(root: Path, base: str | None, branch: str | None, do_rebase: bool) -> int:
    """Run `deliver prepare`. Return the exit code."""
    config = config_of(root)
    name = find_base(root, config, base)
    git(root, "fetch", "origin", name)
    if branch:
        create_branch(root, branch)
    report = Report(name, current_branch(root), *counts(root, name), status_files(root))
    print_report(report, config)
    if do_rebase and report.behind:
        why = rebase(root, name, report.branch)
        if why:
            print(f"stone deliver prepare: no rebase. {why}")
            return 1
        print(f"Rebased on origin/{name}.")
    if not report.files and not report.ahead:
        print("stone deliver prepare: the tree is clean and the branch has no commit to ship. Ask what goes in the PR.")
        return 1
    return 0


def fast_forward(root: Path, base: str, branch: str) -> str | None:
    """Fast-forward the local base branch to origin/<base>. Return why it stopped, or None."""
    if git(root, "rev-parse", "--verify", "-q", f"refs/heads/{base}", check=False).returncode != 0:
        return None  # no local base branch, so nothing is old
    if branch == base:
        done = git(root, "merge", "--ff-only", f"origin/{base}", check=False)
    else:
        done = git(root, "fetch", "origin", f"{base}:{base}", check=False)  # no "+": it refuses a non-fast-forward
    if done.returncode == 0:
        return None
    return f"local {base} cannot fast-forward ({(done.stderr or done.stdout).strip()}). Flag it. Do not reset it."


def wrap(root: Path, base: str | None, pr: str | None) -> int:
    """Run `deliver wrap`. Return the exit code: non-zero if the checks are not all green, or a stop."""
    if shutil.which("gh") is None:
        raise DeliverError("gh is not on PATH.")
    name = find_base(root, config_of(root), base)
    checks = subprocess.run(["gh", "pr", "checks", *([pr] if pr else [])], cwd=root, capture_output=True, text=True)
    print((checks.stdout + checks.stderr).strip() or "gh pr checks printed nothing.")
    status = {0: "all checks pass", 8: "checks are pending"}.get(checks.returncode, "a check failed, or gh failed")
    print(f"Checks: {status}.")
    git(root, "fetch", "origin", name)
    why = fast_forward(root, name, current_branch(root))
    print(f"Local {name}: {why or 'at origin, or not present'}")
    return 1 if why and checks.returncode == 0 else checks.returncode


def add_parser(commands: Any) -> None:
    """Add the deliver command group to the subparsers of the CLI."""
    deliver = commands.add_parser("deliver", help="Do the git steps before and after a PR (D148).")
    sub = deliver.add_subparsers(dest="deliver_command", required=True)
    prep = sub.add_parser("prepare", help="Fetch the base, count the lag, list the changes, find the Profile line.")
    prep.add_argument("--branch", help="Create this branch from HEAD first. Use feature/, fix/, or chore/.")
    prep.add_argument("--rebase", action="store_true", help="Rebase on the base if the branch is behind. Not a pushed branch.")
    wrap_cli = sub.add_parser("wrap", help="Print the PR checks. Fast-forward the local base branch.")
    wrap_cli.add_argument("pr", nargs="?", help="The PR number, URL, or branch. Default: the PR of this branch.")
    for cli in (prep, wrap_cli):
        cli.add_argument("--base", help="The integration branch. Default: from the repo config.")
        cli.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")


def main(args: argparse.Namespace) -> int:
    """Run `stone deliver <command>`. Return the exit code."""
    try:
        if args.deliver_command == "prepare":
            return prepare(args.root, args.base, args.branch, args.rebase)
        return wrap(args.root, args.base, args.pr)
    except DeliverError as error:
        print(f"stone deliver {args.deliver_command}: {error}")
        return 2
