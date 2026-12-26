"""`stone verify`: the one check of a repo. An agent runs it before a push, and CI runs the same command.

It runs these steps and stops at the first failure: the oracle guard, the required tests (K27), the command of the
`check` key, and each of the `slow_checks` whose paths changed. A change that has only files under docs/ runs
`docs_check` in place of `check`, or no command if the repo has no `docs_check`.

A pass in the clean worktree is saved. The next run on the same commit, such as the one of the pre-push hook, then
runs only the first two steps.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from stone import __version__, hooks, oracle_guard, record, tests_check
from stone.config import ConfigError, default_base, is_release, load, read, require_local_base, section

DEFAULT_NODE = "24"
DEFAULT_TZ = "UTC"
TAIL_LINES = 40
DOCS_FOLDER = "docs/"
SOURCE = "git+https://github.com/brawblan/ai-workflow"
# Git sets these for a hook, at least in a linked worktree. With them, each git command of a check uses that
# repo, even in the clean worktree or in the temp repo of a test.
REPO_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                  "GIT_NAMESPACE", "GIT_PREFIX")


class VerifyError(Exception):
    """The run cannot start."""


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, errors="surrogateescape")
    if done.returncode != 0:
        raise VerifyError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text)[:3])


def check_version(config: dict[str, Any]) -> None:
    """Raise if this `stone` is older than the version of the repo: it can miss a check."""
    wanted = str(config["framework_version"])
    if _version(__version__) < _version(wanted):
        ref = config.get("framework_commit") or f"v{wanted}"
        raise VerifyError(f"this stone is {__version__}, and the repo needs {wanted}. Install it: "
                          f'pip install "cornerstone-stone @ {SOURCE}@{ref}#subdirectory=stone"')


def setup_notes(root: Path, config: dict[str, Any]) -> list[str]:
    """Return a line for each part of the setup on this computer that is old or off. They fail no check."""
    notes = []
    main = Path(_git(root, "worktree", "list", "--porcelain").splitlines()[0].removeprefix("worktree "))
    try:
        theirs = read(main).get("framework_version", "")
    except (ConfigError, AttributeError):  # the file is not valid, or it is not a map
        theirs = ""
    if theirs and _version(str(theirs)) < _version(str(config["framework_version"])):
        notes.append(f"note: the main checkout {main} has Cornerstone {theirs}, and this branch has "
                     f"{config['framework_version']}. The desktop app can load the old skills from there. Pull it.")
    hook = root / _git(root, "rev-parse", "--git-path", "hooks/pre-push").strip()
    if (root / hooks.PATH).is_file() and not os.access(hook, os.X_OK):
        notes.append("note: the pre-push hook is off, so a push runs no check. Turn it on: stone hook install")
    return notes


def changed_files(root: Path, base: str, paths: list[str] | None = None) -> list[str]:
    """Return the files that differ from the commit where the branch started: committed, edited, and new.

    With `paths`, return only the files that match one: a folder, a file, or a glob. A match too many costs a slow
    check, and a miss skips one. So a glob also takes the files in a folder that it matches, and `[id]` is a name.
    """
    fork = _git(root, "merge-base", base, "HEAD").strip()
    only = ["--"] if paths else []
    for path in paths or []:
        pattern = path.rstrip("/").replace("[", "\\[")
        only += [f":(glob){pattern}", f":(glob){pattern}/**"]
    tracked = _git(root, "diff", "--name-only", "--no-renames", "-z", fork, *only)
    new = _git(root, "ls-files", "--others", "--exclude-standard", "-z", *only)
    return sorted({name for name in (tracked + new).split("\0") if name})


def command_of(config: dict[str, Any], files: list[str], every: bool) -> tuple[str, str]:
    """Return the command for a change, and the line that says why."""
    if every:
        return config["check"], f"{len(files)} file(s) changed, and each check runs,"
    if files and all(name.startswith(DOCS_FOLDER) for name in files):
        return config.get("docs_check", ""), f"{len(files)} file(s) changed, all under {DOCS_FOLDER}"
    return config["check"], f"{len(files)} file(s) changed"


def slow_commands(root: Path, base: str, config: dict[str, Any], every: bool) -> list[str]:
    """Return the slow checks that this change needs. Print the name of each one that it does not need."""
    found = []
    for entry in config.get("slow_checks", []):
        if every or changed_files(root, base, entry["paths"]):
            found.append(entry["run"])
        else:
            print(f"skip {entry['run']}: no change in {', '.join(entry['paths'])}. To run it: stone verify --all")
    return found


def _matches(actual: str, wanted: str) -> bool:
    return actual == wanted or actual.startswith(wanted + ".")


def node_folder(version: str, env: Mapping[str, str]) -> str | None:
    """Return the folder to put first in PATH: "" if PATH has the version, None if this machine has none."""
    if shutil.which("node", path=env.get("PATH")):
        found = subprocess.run(["node", "--version"], env=dict(env), capture_output=True, text=True)
        if _matches(found.stdout.strip().lstrip("v"), version):
            return ""
    nvm = Path(env.get("NVM_DIR") or Path.home() / ".nvm") / "versions" / "node"
    folders = sorted((path for path in nvm.glob("v*") if _matches(path.name.lstrip("v"), version)),
                     key=lambda path: _version(path.name))
    return str(folders[-1] / "bin") if folders and (folders[-1] / "bin").is_dir() else None


def environment(config: dict[str, Any], base_env: Mapping[str, str]) -> dict[str, str]:
    """Return the variables of the command: a fixed time zone, and the Node version of the repo.

    A Node version that the repo config names must exist. The default version does not have to.
    """
    settings = section(config, "verify")
    env = dict(base_env, TZ=settings.get("tz", DEFAULT_TZ))
    folder = node_folder(settings.get("node", DEFAULT_NODE), env)
    if folder:
        env["PATH"] = folder + os.pathsep + env.get("PATH", "")
    if folder is None and "node" in settings:
        raise VerifyError(f"Node {settings['node']} is not on PATH or in nvm. Install it, or change 'verify.node'.")
    return env


@contextlib.contextmanager
def clean_tree(root: Path) -> Iterator[Path]:
    """Check out HEAD in a new worktree, and remove it after the run."""
    holder = Path(tempfile.mkdtemp(prefix="stone-verify-"))
    path = holder / "tree"
    try:
        _git(root, "worktree", "add", "--detach", str(path), "HEAD")
        yield path
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(path)], cwd=root, capture_output=True)
        shutil.rmtree(holder, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=root, capture_output=True)


def run_command(command: str, cwd: Path, env: dict[str, str], log: Path) -> bool:
    """Run the command. If it fails, run it once more, because a test can be flaky. Write the output to the log."""
    for attempt in (1, 2):
        start = time.monotonic()
        with open(log, "ab") as out:
            passed = subprocess.run(command, cwd=cwd, env=env, shell=True, stdout=out,
                                    stderr=subprocess.STDOUT).returncode == 0
        seconds = f"{time.monotonic() - start:.0f}s"
        if passed:
            print(f"ok   {command} ({seconds}{', failed once before: a flaky test?' if attempt == 2 else ''})")
            return True
        print(f"FAIL {command} ({seconds}, run {attempt} of 2)", flush=True)
    print("\n".join(log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-TAIL_LINES:]))
    return False


def run_in_ci(command: str, cwd: Path, env: dict[str, str]) -> bool:
    """Run the command one time, and show its output. A second run in CI costs minutes."""
    sys.stdout.flush()
    return subprocess.run(command, cwd=cwd, env=env, shell=True).returncode == 0


def fast_checks(cwd: Path, base: str, files: list[str], fmt: str) -> bool:
    """Run the oracle guard and the required tests. They take seconds, so they come first."""
    lines = oracle_guard.run(cwd, base)
    for line in lines:
        print(line.text)
    if any(line.failed for line in lines):
        return False
    return not tests_check.active(cwd, files) or tests_check.run(cwd, base, fmt) == 0


def run_commands(commands: list[str], cwd: Path, env: dict[str, str], ci: bool) -> bool:
    """Run the commands in order. Stop at the first one that fails."""
    if ci:
        return all(run_in_ci(command, cwd, env) for command in commands)
    log = Path(tempfile.gettempdir()) / f"stone-verify-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}.log"
    passed = all(run_command(command, cwd, env, log) for command in commands)
    print(f"log: {log}")
    return passed


def verify(root: Path, base: str | None = None, in_place: bool = False, ci: bool = False, every: bool = False,
           again: bool = False) -> int:
    """Run the check. Return 0 if it passes, and 1 if a step fails."""
    for name in REPO_VARIABLES:
        os.environ.pop(name, None)
    config = load(root)
    check_version(config)
    base = default_base(config, root) if base is None else require_local_base(root, base)
    env = environment(config, os.environ)
    in_place = in_place or ci or not section(config, "verify").get("clean_worktree", True)
    if not ci:
        for note in setup_notes(root, config):
            print(note)
    if not in_place and _git(root, "status", "--porcelain").strip():
        print("note: the run uses HEAD. It does not see your changes that are not committed.")
    with contextlib.nullcontext(root) if in_place else clean_tree(root) as cwd:
        files = changed_files(cwd, base)
        every = every or is_release(config, base)
        command, why = command_of(config, files, every)
        print(f"stone verify: {why} since {base}.")
        passed = fast_checks(cwd, base, files, "github" if ci else "text")
        commands = [command] * bool(command) + slow_commands(cwd, base, config, every) if passed else []
        if commands:
            saved = None if in_place else record.path_of(cwd, base, section(config, "verify"))
            if saved and not again and (when := record.passed_at(saved, commands)):
                print(f"ok   {', '.join(commands)} (passed for this commit at {when}. To repeat: stone verify --again)")
            else:
                if saved:
                    record.forget(saved)
                passed = run_commands(commands, cwd, env, ci)
                if saved and passed:
                    record.save(saved, commands)
                elif saved:  # another run on the commit can end first and save a pass
                    record.forget(saved)
    print(f"stone verify: {'pass' if passed else 'FAIL'}.")
    return 0 if passed else 1


def add_parser(commands: Any) -> None:
    cli = commands.add_parser("verify", help="Run the one check of the repo: the oracle guard, the required tests, "
                                             "the 'check' command, and the slow checks that the change needs.")
    cli.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    cli.add_argument("--base", help="The base ref. Default: origin/<branches.integration or branches.main>.")
    cli.add_argument("--in-place", action="store_true",
                     help="Run in this checkout, not in a clean worktree. It also tests changes that are not committed.")
    cli.add_argument("--all", action="store_true", help="Run 'check' and each of the slow checks, for a release.")
    cli.add_argument("--again", action="store_true", help="Run the check also if it passed for this commit before.")
    cli.add_argument("--ci", action="store_true", help="Run in place, one time, and show all the output.")


def main(args: Any) -> int:
    try:
        return verify(args.root, args.base, args.in_place, args.ci, args.all, args.again)
    except (VerifyError, ConfigError, OSError) as error:
        print(f"stone verify: {error}")
        return 2
