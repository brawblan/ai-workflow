"""`stone pr-create` and `stone pr-edit`: run the PR body checks, then call gh if they pass."""

from __future__ import annotations

import argparse
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone import gate

COMMANDS = ("pr-create", "pr-edit")
CHECK_SCRIPT = Path(".cornerstone/checks/change_size.py")
BLOCKED_FLAGS = frozenset({
    "--body", "-b", "--fill", "-f", "--fill-first", "--fill-verbose", "--editor", "-e",
    "--web", "-w", "--template", "-T",
})
BLOCKED_PREFIXES = ("--body=", "--template=")


@dataclass(frozen=True)
class Options:
    """The parsed arguments of one command."""

    command: str
    body_file: str
    base: str | None
    dry_run: bool
    root: Path
    target: str | None
    unknown: list[str]


@dataclass(frozen=True)
class Check:
    """The result of one check."""

    name: str
    passed: bool
    output: str


def parse(command: str, argv: list[str]) -> Options:
    """Parse the arguments of the command. Unknown arguments keep their order."""
    parser = argparse.ArgumentParser(prog=f"stone {command}", allow_abbrev=False)
    parser.add_argument("--body-file", "-F", required=True, help="The PR body file.")
    parser.add_argument("--base", "-B", help="The base branch for K7 and gh.")
    parser.add_argument("--dry-run", action="store_true", help="Run the checks. Do not call gh.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    if command == "pr-edit":
        parser.add_argument("target", help="The PR number, URL, or branch. Give it first.")
    args, unknown = parser.parse_known_args(argv)
    return Options(command, args.body_file, args.base, args.dry_run, args.root,
                   getattr(args, "target", None), unknown)


def refuse_reason(unknown: list[str], body_file: str) -> str | None:
    """Return why the arguments are refused, or None."""
    for arg in unknown:
        flag = arg.split("=", 1)[0]
        if flag in BLOCKED_FLAGS or arg.startswith(BLOCKED_PREFIXES):
            return f"use --body-file; {flag} changes the body"
    if body_file == "-":
        return "give a file; standard input cannot be read twice"
    return None


def body_error(body_file: str) -> str | None:
    """Return why the body file cannot be read, or None."""
    try:
        with open(body_file, "rb"):
            return None
    except OSError as error:
        return f"cannot read {body_file}: {error.strerror}"


def check_args(opts: Options) -> str | None:
    """Return the reason that the arguments are refused, or None."""
    return refuse_reason(opts.unknown, opts.body_file) or body_error(opts.body_file)


def k7_base(config: dict[str, Any], base: str | None) -> str:
    """Return the base ref for K7."""
    if base is None:
        return gate.default_base(config)
    return base if base.startswith("origin/") else f"origin/{base}"


def run_check(root: Path, name: str, cmd: list[str]) -> Check:
    """Run one check and return its result."""
    done = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
    return Check(name, done.returncode == 0, (done.stdout + done.stderr).strip())


def run_checks(root: Path, body: str, base: str, script: Path) -> list[Check]:
    """Run K17, K14, and K7, in this order. Run all three even if one fails."""
    py = sys.executable
    commands = [
        ("K17", [py, "-m", "stone", "check-writing", body, "--mode", "block"]),
        ("K14", [py, "-m", "stone", "check-evidence", body, "--mode", "block"]),
        ("K7", [py, str(script), base, "--body", body, "--mode", "block"]),
    ]
    return [run_check(root, name, cmd) for name, cmd in commands]


def print_results(checks: list[Check]) -> None:
    """Print one line for each check."""
    for check in checks:
        print(f"{check.name}: {'pass' if check.passed else 'FAIL'}")


def print_failures(command: str, failed: list[Check]) -> None:
    """Print the output of each failed check, and the summary line."""
    for check in failed:
        print()
        print(f"{check.name} findings:")
        print(check.output)
    verb = "opened" if command == "pr-create" else "edited"
    print(f"stone {command}: {len(failed)} check(s) failed. No PR was {verb}.")


def gh_command(opts: Options, body: str) -> list[str]:
    """Return the gh command. gh runs in the repo root, so it gets the absolute body path."""
    if opts.command == "pr-create":
        cmd = ["gh", "pr", "create"]
    else:
        cmd = ["gh", "pr", "edit", *([opts.target] if opts.target else [])]
    cmd += ["--body-file", body]
    if opts.base is not None:
        cmd += ["--base", opts.base.removeprefix("origin/")]
    return cmd + opts.unknown


def preflight(opts: Options) -> tuple[str | None, str]:
    """Return (error, K7 base). The error is None if every input is valid."""
    if reason := check_args(opts):
        return reason, ""
    if not opts.dry_run and shutil.which("gh") is None:
        return "gh is not on PATH.", ""
    try:
        config = gate.load_config(opts.root)
    except gate.GateError as error:
        return str(error), ""
    if not (opts.root / CHECK_SCRIPT).exists():
        return f"{CHECK_SCRIPT}: no file. Run stone render first.", ""
    return None, k7_base(config, opts.base)


def main(command: str, argv: list[str]) -> int:
    """Run `stone <command> <argv...>`. Return the exit code."""
    opts = parse(command, argv)
    error, base = preflight(opts)
    if error:
        print(f"stone {command}: {error}")
        return 2
    body = str(Path(opts.body_file).resolve())
    checks = run_checks(opts.root, body, base, (opts.root / CHECK_SCRIPT).resolve())
    print_results(checks)
    failed = [check for check in checks if not check.passed]
    if failed:
        print_failures(command, failed)
        return 1
    cmd = gh_command(opts, body)
    if opts.dry_run:
        print(f"stone {command}: checks passed. gh command:")
        print(shlex.join(cmd))
        return 0
    if command == "pr-edit":
        print("Note: CI reads the new body only after a new commit, or a close and reopen.")
    sys.stdout.flush()  # print our lines before gh prints its own
    return subprocess.run(cmd, cwd=opts.root).returncode
