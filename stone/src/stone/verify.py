"""`stone verify`: run the checks of the repo in a clean worktree, with a retry, a log, and a short report (D142)."""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from stone import gate, tests_check

KEY = "verify"
FIELDS = ("command", "node", "tz", "clean_worktree")
FORMS = "Use a map with the keys command, node, tz, and clean_worktree."
DEFAULT_NODE = "24"
DEFAULT_TZ = "UTC"
TAIL_LINES = 40
DOCS_FOLDER = "docs/"
NODE_VERSION = re.compile(r"^\d+(\.\d+){0,2}$")


@dataclass(frozen=True)
class Settings:
    """The values of one run. Each comes from `verify`, or from its default."""

    command: str
    node: str
    node_set: bool  # True if the repo config names the Node version. Then a missing Node is an error.
    tz: str
    clean: bool


@dataclass(frozen=True)
class Step:
    name: str
    command: str


@dataclass
class Outcome:
    """The result of one step."""

    step: Step
    passed: bool
    seconds: float
    attempts: int
    output: str


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `verify` key."""
    if KEY not in config:
        return []
    section = config[KEY]
    if not isinstance(section, dict):
        return [f"The {KEY} value is not valid. {FORMS}"]
    found = [f"'{KEY}.{key}' is not a key. Use command, node, tz, or clean_worktree."
             for key in sorted(set(section) - set(FIELDS), key=str)]
    found += [f"'{KEY}.{key}' must be a text." for key in ("command", "tz") if key in section and not _text(section[key])]
    return found + _node_and_clean_problems(section)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _node_and_clean_problems(section: dict[str, Any]) -> list[str]:
    found = []
    if "node" in section and not (isinstance(section["node"], str) and NODE_VERSION.match(section["node"])):
        found.append(f"'{KEY}.node' must be a version in quotes, for example \"24\".")
    if "clean_worktree" in section and not isinstance(section["clean_worktree"], bool):
        found.append(f"'{KEY}.clean_worktree' must be true or false.")
    return found


def command_of(config: dict[str, Any]) -> str:
    """Return the command of a run: `verify.command`, else `commands.all_checks`, else an empty text."""
    section = config.get(KEY)
    own = section.get("command") if isinstance(section, dict) else None
    return str(own or (config.get("commands") or {}).get("all_checks") or "").strip()


def tz_of(config: dict[str, Any]) -> str:
    """Return the time zone of a run: `verify.tz`, else UTC."""
    section = config.get(KEY)
    return str(section.get("tz") or DEFAULT_TZ) if isinstance(section, dict) else DEFAULT_TZ


def settings(config: dict[str, Any]) -> Settings:
    """Return the settings of a run. Raise GateError if the repo has no command to run."""
    if found := problems(config):
        raise gate.GateError(found[0])
    section = config.get(KEY) or {}
    command = command_of(config)
    if not command:
        raise gate.GateError(f"{gate.CONFIG}: no command to run. Set 'commands.all_checks' or '{KEY}.command'.")
    return Settings(command, section.get("node", DEFAULT_NODE), "node" in section,
                    section.get("tz", DEFAULT_TZ), section.get("clean_worktree", True))


def stone_command(*args: str) -> str:
    """Return a shell command that runs this `stone`, so a clean worktree uses the same code."""
    return " ".join([shlex.quote(sys.executable), "-m", "stone", *(shlex.quote(arg) for arg in args)])


def docs_steps(base: str) -> list[Step]:
    """Return the checks for a change that has only files under docs/. The unit suite does not run."""
    return [Step("stone check", stone_command("check")),
            Step("K17 writing", stone_command("check-writing", "--diff", base, "--mode", "block")),
            Step("R1 to R4 rules", stone_command("check-rules", "--base", base))]


def command_steps(command: str) -> list[Step]:
    """Return one step for each command that a top-level '&&' joins. A command that cannot split stays one step."""
    return [Step(part, part) for part in gate.split_commands(command)]


def changed_files(root: Path, base: str) -> list[str]:
    """Return the files that HEAD changes since the merge base with `base`."""
    done = subprocess.run(["git", "diff", "--name-only", "--no-renames", f"{base}...HEAD"], cwd=root,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise gate.GateError(f"cannot compare HEAD with {base}: {done.stderr.strip()} Run git fetch.")
    return [line for line in done.stdout.splitlines() if line]


def docs_only(files: list[str]) -> bool:
    return bool(files) and all(name.startswith(DOCS_FOLDER) for name in files)


def _matches(actual: str, wanted: str) -> bool:
    return actual == wanted or actual.startswith(wanted + ".")


def node_bin(version: str, env: Mapping[str, str]) -> tuple[str, str]:
    """Return (the folder to put first in PATH, a problem). The folder is empty if PATH has the version."""
    if shutil.which("node", path=env.get("PATH")):
        found = subprocess.run(["node", "--version"], env=dict(env), capture_output=True, text=True)
        if _matches(found.stdout.strip().lstrip("v"), version):
            return "", ""
    nvm = Path(env.get("NVM_DIR") or Path.home() / ".nvm") / "versions" / "node"
    folders = sorted((path for path in nvm.glob("v*") if _matches(path.name.lstrip("v"), version)),
                     key=lambda path: [int(part) for part in re.findall(r"\d+", path.name)])
    if folders and (folders[-1] / "bin").is_dir():
        return str(folders[-1] / "bin"), ""
    return "", f"Node {version} is not on PATH or in {nvm}."


def environment(conf: Settings, base_env: Mapping[str, str]) -> tuple[dict[str, str], str]:
    """Return the env of the steps, and a note. The note says that the Node version is missing.

    A Node version that the repo config names must exist. The default version does not have to.
    """
    env = dict(base_env, TZ=conf.tz)
    folder, problem = node_bin(conf.node, env)
    if folder:
        env["PATH"] = folder + os.pathsep + env.get("PATH", "")
    if problem and conf.node_set:
        raise gate.GateError(f"{problem} Install it, or change 'verify.node'.")
    return env, problem


@contextlib.contextmanager
def clean_tree(root: Path) -> Iterator[Path]:
    """Check out HEAD in a new worktree, and remove it after the run."""
    holder = Path(tempfile.mkdtemp(prefix="stone-verify-"))
    path = holder / "tree"
    done = subprocess.run(["git", "worktree", "add", "--detach", str(path), "HEAD"], cwd=root,
                          capture_output=True, text=True)
    if done.returncode != 0:
        shutil.rmtree(holder, ignore_errors=True)
        raise gate.GateError(f"cannot make a clean worktree: {done.stderr.strip()}")
    try:
        yield path
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(path)], cwd=root, capture_output=True)
        shutil.rmtree(holder, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=root, capture_output=True)


def _once(step: Step, cwd: Path, env: dict[str, str]) -> tuple[bool, str]:
    done = subprocess.run(step.command, cwd=cwd, env=env, shell=True, capture_output=True, text=True)
    return done.returncode == 0, done.stdout + done.stderr


def run_step(step: Step, cwd: Path, env: dict[str, str], log: Any) -> Outcome:
    """Run a step. If it fails, run it once more. Write each run to the log."""
    start = time.monotonic()
    output, passed, attempts = "", False, 0
    while attempts < 2 and not passed:
        attempts += 1
        passed, output = _once(step, cwd, env)
        log.write(f"== {step.name} (run {attempts}): {'pass' if passed else 'FAIL'}\n{output}\n")
        log.flush()
    return Outcome(step, passed, time.monotonic() - start, attempts, output)


def tail(output: str, lines: int = TAIL_LINES) -> str:
    return "\n".join(output.strip().splitlines()[-lines:])


def report(outcome: Outcome) -> str:
    """Return the text for one step: one line if it passed, the last lines of its output if it failed."""
    seconds = f"{outcome.seconds:.1f}s"
    if outcome.passed:
        flaky = " (failed once, passed on the second run)" if outcome.attempts > 1 else ""
        return f"ok   {outcome.step.name} [{seconds}]{flaky}"
    return f"FAIL {outcome.step.name} [{seconds}, 2 runs]\n{tail(outcome.output)}"


def _dirty(root: Path) -> int:
    done = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True)
    return len(done.stdout.splitlines()) if done.returncode == 0 else 0


def plan(root: Path, config: dict[str, Any], base: str) -> tuple[list[Step], str]:
    """Return the steps, and the line that says why. A change with only docs/ files gets the short list."""
    files = changed_files(root, base)
    extra = ([Step("K27 tests", stone_command("check-tests", "--base", base))]
             if tests_check.active(root, config, files) else [])
    if docs_only(files):
        return docs_steps(base) + extra, f"{len(files)} file(s) changed, all under {DOCS_FOLDER}: no unit suite."
    return command_steps(settings(config).command) + extra, f"{len(files)} file(s) changed: all checks."


def run(root: Path, base: str | None, log_path: Path | None, in_place: bool) -> int:
    """Run the steps. Return 0 if all pass, 1 if a step fails. Raise GateError if the run cannot start."""
    config = gate.load_config(root)
    base = base or gate.default_base(config)
    conf = settings(config)
    steps, why = plan(root, config, base)
    env, note = environment(conf, os.environ)
    log_path = log_path or Path(tempfile.gettempdir()) / f"stone-verify-{datetime.now():%Y%m%d-%H%M%S}.log"
    print(f"stone verify: base {base}. {why}")
    if note:
        print(f"note: {note} The run uses the Node on PATH.")
    use_clean = conf.clean and not in_place
    if use_clean and (count := _dirty(root)):
        print(f"note: {count} uncommitted change(s) are not in the clean worktree. Commit them first.")
    with contextlib.ExitStack() as stack:
        cwd = stack.enter_context(clean_tree(root)) if use_clean else root
        log = stack.enter_context(open(log_path, "w", encoding="utf-8"))
        return _run_all(steps, cwd, env, log, log_path)


def _run_all(steps: list[Step], cwd: Path, env: dict[str, str], log: Any, log_path: Path) -> int:
    for number, step in enumerate(steps, 1):
        outcome = run_step(step, cwd, env, log)
        print(report(outcome))
        if not outcome.passed:
            print(f"log: {log_path}")
            print(f"stone verify: FAIL at step {number} of {len(steps)}.")
            return 1
    print(f"log: {log_path}")
    print(f"stone verify: pass, {len(steps)} step(s).")
    return 0


def add_parser(commands: Any) -> None:
    """Add the verify command to the subparsers of the CLI."""
    cli = commands.add_parser("verify", help="Run the checks of the repo in a clean worktree, with a retry "
                                             "and a log. Show only the failing step (D142).")
    cli.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    cli.add_argument("--base", help="The base ref. Default: origin/<branches.integration or branches.main>.")
    cli.add_argument("--log", type=Path, help="The log file. Default: a new file in the temp folder.")
    cli.add_argument("--in-place", action="store_true",
                     help="Run in this checkout, not in a clean worktree. It also tests uncommitted files.")


def main(args: argparse.Namespace) -> int:
    try:
        return run(args.root, args.base, args.log, args.in_place)
    except gate.GateError as error:
        print(f"stone verify: {error}")
        return 2
