"""`stone release tag` and `stone release verify`: the checks and the commands after the release PR (D143).

Both call `git` and `gh` through one runner, so a test can give fake answers. `tag` only reads, and it
prints the commands that create the tag and the release. `--run` runs them after a question.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from stone import release

Runner = Callable[[list[str]], tuple[int, str]]
ASSETS = ("stone.pyz", "stone.pyz.sha256")
WORKFLOWS = ("pages", "zipapp")
MERGE_SUBJECT = re.compile(r"^Merge pull request #\d+ from [^/\s]+/dev$")
RULESET_DOC = "framework/adapters/claude-code.md (the tag rulesets)"
STEP_8 = ("Step 8: move this repo to the new version. Run `stone upgrade --apply`. "
          "Commit the config change alone, with the trailer `Role: human`. Then commit the generated files alone.")


@dataclass(frozen=True)
class Check:
    """The result of one test. `fix` says what to do if it failed."""

    name: str
    ok: bool
    fix: str = ""


def make_runner(root: Path) -> Runner:
    """Return a runner of commands in the repo. It returns the exit code and the text (stdout, plus stderr on a failure)."""
    def run(command: list[str]) -> tuple[int, str]:
        try:
            done = subprocess.run(command, cwd=root, capture_output=True, text=True)
        except FileNotFoundError:
            return 127, f"{command[0]}: command not found. Install it, and sign in with `gh auth login`."
        return done.returncode, done.stdout if done.returncode == 0 else done.stdout + done.stderr
    return run


def repo_of(run: Runner) -> str:
    """Return `owner/name` of the repo that `gh` sees. Raise ReleaseError if it fails."""
    code, text = run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    if code != 0 or "/" not in text:
        raise release.ReleaseError(f"cannot read the repo name: {text.strip()} Run `gh auth status`.")
    return text.strip()


def _rulesets(run: Runner, repo: str) -> Check:
    code, text = run(["gh", "api", f"repos/{repo}/rulesets"])
    fix = f"Set up the two tag rulesets. See {RULESET_DOC}."
    if code != 0:
        return Check("tag rulesets", False, f"`gh api` failed: {text.strip()} Then see {RULESET_DOC}.")
    active = [item for item in json.loads(text) if item.get("target") == "tag" and item.get("enforcement") == "active"]
    return Check(f"tag rulesets ({len(active)} active, 2 needed)", len(active) >= 2, fix)


def _tag_is_free(run: Runner, tag: str) -> Check:
    code, text = run(["git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}"])
    fix = "Do not move a tag. Release a new patch version, and run this command for it."
    return Check(f"tag {tag} does not exist", code == 0 and not text.strip(), fix)


def _main_commit(run: Runner) -> tuple[Check, str]:
    """Return the check that origin/main is the merge commit of the release PR, and its SHA."""
    fix = "Merge the release PR (dev into main) with a merge commit. Do not squash. Then run this command again."
    code, text = run(["git", "fetch", "origin", "main"])
    if code != 0:
        return Check("origin/main is the merge commit of the release PR", False, f"`git fetch` failed: {text.strip()}"), ""
    _, sha = run(["git", "rev-parse", "origin/main"])
    _, subject = run(["git", "log", "-1", "--format=%s", "origin/main"])
    return Check(f"origin/main is the merge commit of the release PR ({subject.strip()})",
                 bool(MERGE_SUBJECT.match(subject.strip())), fix), sha.strip()


def _pyproject(run: Runner, version: str) -> Check:
    _, text = run(["git", "show", "origin/main:stone/pyproject.toml"])
    found = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    fix = "Run `stone release prep` in a PR into dev, and release again."
    return Check(f"stone/pyproject.toml on origin/main has {version}", bool(found) and found.group(1) == version, fix)


def tag_checks(run: Runner, repo: str, version: str) -> tuple[list[Check], str]:
    """Return the checks before the tag, and the SHA of origin/main."""
    commit, sha = _main_commit(run)
    return [_rulesets(run, repo), _tag_is_free(run, f"v{version}"), commit, _pyproject(run, version)], sha


def publish_commands(repo: str, version: str, sha: str, notes: Path) -> list[list[str]]:
    """Return the commands that create the tag and the release."""
    tag = f"v{version}"
    return [["git", "tag", tag, sha], ["git", "push", "origin", tag],
            ["gh", "release", "create", tag, "--repo", repo, "--verify-tag", "--title", f"Cornerstone {version}",
             "--notes-file", str(notes)]]


def show(checks: list[Check]) -> bool:
    """Print each check. Return True if all pass."""
    for check in checks:
        print(f"{'ok  ' if check.ok else 'FAIL'} {check.name}")
        if not check.ok:
            print(f"     fix: {check.fix}")
    return all(check.ok for check in checks)


def tag(root: Path, version: str, run_it: bool, runner: Runner | None = None,
        ask: Callable[[str], str] = input) -> int:
    """Test the release, and print the commands. With `run_it`, run them after a question. Return 0, or 1 if a test fails."""
    run = runner or make_runner(root)
    release.entry_of(root, version)
    repo = repo_of(run)
    checks, sha = tag_checks(run, repo, version)
    if not show(checks):
        print("stone release tag: FAIL. Nothing was created.")
        return 1
    notes = Path(tempfile.gettempdir()) / f"stone-release-notes-{version}.md"
    commands = publish_commands(repo, version, sha, notes)
    print(f"\nTag v{version} on {sha}. Run these commands from {root.resolve()}:")
    print(f"  stone release notes {version} --output {notes}")
    print("\n".join("  " + " ".join(command) for command in commands))
    if not run_it:
        print("Add --run to run them after a question. A cloud session cannot create a tag, so run them on your computer.")
        return 0
    if ask(f"Tag v{version} on {sha[:9]} and publish? [y/N] ").strip().lower() != "y":
        print("Stopped. Nothing was created.")
        return 1
    release.notes(root, version, notes)
    return _run_all(run, commands)


def _run_all(run: Runner, commands: list[list[str]]) -> int:
    for command in commands:
        code, text = run(command)
        if code != 0:
            print(f"FAIL {' '.join(command)}\n{text.strip()}\nFix the cause, then run the failed command by hand.")
            return 1
        print(f"ran  {' '.join(command)}")
    print("Done. Next: stone release verify, after the workflows run.")
    return 0


def _workflow_check(run: Runner, repo: str, tag_name: str, name: str) -> Check:
    code, text = run(["gh", "run", "list", "--repo", repo, "--branch", tag_name, "--limit", "30",
                      "--json", "workflowName,status,conclusion,databaseId"])
    if code != 0:
        return Check(f"workflow {name}", False, f"`gh run list` failed: {text.strip()}")
    runs = [item for item in json.loads(text) if item.get("workflowName") == name]
    if any(item.get("conclusion") == "success" for item in runs):
        return Check(f"workflow {name} passed", True)
    if not runs:
        return Check(f"workflow {name} ran", False, f"No run for {tag_name}. The tag push or the release publish starts it.")
    last = runs[0]
    if last.get("status") != "completed":
        return Check(f"workflow {name} passed", False, "It is still running. Wait, and run this command again.")
    return Check(f"workflow {name} passed", False,
                 f"It ended with {last.get('conclusion')}. Read the log, fix the cause, then run: gh run rerun {last.get('databaseId')}")


def _assets_check(run: Runner, repo: str, tag_name: str, folder: Path) -> list[Check]:
    code, text = run(["gh", "release", "download", tag_name, "--repo", repo, "--dir", str(folder),
                      *(arg for name in ASSETS for arg in ("--pattern", name))])
    missing = [name for name in ASSETS if not (folder / name).is_file()]
    if code != 0 or missing:
        fix = f"The zipapp workflow attaches them when it runs. Read: {text.strip() or 'no output'}"
        return [Check(f"release assets {', '.join(ASSETS)}", False, fix)]
    expected = (folder / ASSETS[1]).read_text(encoding="utf-8").split()[:1]
    actual = hashlib.sha256((folder / ASSETS[0]).read_bytes()).hexdigest()
    return [Check("release assets exist", True),
            Check("checksum of stone.pyz", expected == [actual],
                  "The file and its checksum differ. Do not use the release. Release a new patch version.")]


def verify(root: Path, version: str, runner: Runner | None = None) -> int:
    """Test the workflows and the assets of a release. Return 0 if all pass, else 1."""
    run = runner or make_runner(root)
    release.entry_of(root, version)
    repo, tag_name = repo_of(run), f"v{version}"
    folder = Path(tempfile.mkdtemp(prefix="stone-release-"))
    checks = [_workflow_check(run, repo, tag_name, name) for name in WORKFLOWS] + _assets_check(run, repo, tag_name, folder)
    passed = show(checks)
    print(f"\nTo run the check of the repo with the new file, from the repo root: python3 {folder / ASSETS[0]} check")
    print(STEP_8)
    print(f"stone release verify: {'pass' if passed else 'FAIL'}.")
    return 0 if passed else 1


def add_parsers(sub: argparse._SubParsersAction) -> None:
    """Add `tag` and `verify` to the subparsers of `stone release`."""
    tag_cli = sub.add_parser("tag", help="Test the merged release PR, then print the commands for the tag and the release.")
    tag_cli.add_argument("version", help="The version, X.Y.Z.")
    tag_cli.add_argument("--run", action="store_true", help="Run the commands after a y/N question. Default: print only.")
    verify_cli = sub.add_parser("verify", help="Test the pages and zipapp runs, the release assets, and the checksum.")
    verify_cli.add_argument("version", help="The version, X.Y.Z.")
    for cli in (tag_cli, verify_cli):
        cli.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")


def main(args: argparse.Namespace) -> int:
    try:
        if args.release_command == "tag":
            return tag(args.root, args.version, args.run)
        return verify(args.root, args.version)
    except release.ReleaseError as error:
        print(f"stone release {args.release_command}: {error}", file=sys.stderr)
        return 2
