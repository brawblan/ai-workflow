"""`stone run` and `stone run-status`: the role runner (D150, D152). This part starts the headless roles."""

from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone import deliver, run_adapter, run_exec, run_journal, run_plan


class RunStartError(Exception):
    """The run cannot start. The command exits with 2."""


GATE_TEXT = {"check": "a program checks it", "human": "pause: a person decides", "skip": "no action"}


def describe(step: run_plan.Step, gates: dict[str, Any]) -> str:
    """Return one line of the plan for a step."""
    if step.kind == "gate":
        return f"{step.label()}: {GATE_TEXT.get(str(gates.get(step.name)), str(gates.get(step.name)))}"
    if step.kind == "checks":
        return f"{step.label()}: K6, K7, and the checks of stone verify. If one fails, run {step.on_fail}."
    if step.interactive:
        return f"{step.label()}: interactive. The runner stops and prints the command."
    return f"{step.label()}: headless role, fresh session"


def plan_of(root: Path, framework: Path, profile_id: str, ticket: str, start: str | None, end: str | None,
            task: str | None) -> tuple[dict[str, Any], list[run_plan.Step], str]:
    """Return the profile, the selected steps, and a note about the progress file."""
    profile = run_plan.load_profile(framework, profile_id)
    config = deliver.config_of(root)
    note = ""
    tasks: list[str] | None = None
    if any("each" in step for step in profile[run_plan.KEY]):
        path = run_plan.progress_path(root, config, ticket)
        if path.is_file() or task:
            tasks = [item["id"] for item in run_plan.read_progress(path)]
            if task and task not in tasks:
                raise run_plan.RunPlanError(f"{path}: no task '{task}'.")
        else:
            note = f"{path}: no file yet. The tasks are not known, so each task group shows once."
    return profile, run_plan.select(run_plan.expand(profile, tasks), start, end, task), note


@dataclass
class Context:
    """What a started run needs for each step."""

    args: argparse.Namespace
    framework: Path
    harness: str
    adapter: dict[str, Any]
    config: dict[str, Any]
    base: str
    journal: dict[str, Any]
    path: Path
    progress: Path
    models: dict[str, str]


def _save(ctx: Context, status: str, step: run_plan.Step | None = None, reason: str = "", detail: str = "") -> None:
    ctx.journal["status"] = status
    ctx.journal["stop"] = {"step": step.n, "reason": reason, "detail": detail} if step else None
    run_journal.write(ctx.path, ctx.journal)


def _passes(path: Path) -> dict[str, bool]:
    return {item["id"]: item["passes"] for item in run_plan.read_progress(path)} if path.is_file() else {}


def _undo_passes(ctx: Context, before: dict[str, bool]) -> list[str]:
    """Restore each `passes` value that a role changed (rule 3). Return the task ids that it changed."""
    changed = [name for name, value in _passes(ctx.progress).items() if before.get(name, value) != value]
    for name in changed:
        run_plan.set_passes(ctx.progress, name, before[name])
    return changed


def _role(ctx: Context, step: run_plan.Step, task: dict[str, Any] | None) -> run_exec.Result:
    """Run the role once. Record the step in the journal before and after."""
    record = {"n": step.n, "kind": "role", "role": step.name, "task": step.task, "state": "running",
              "started": _now(), "head_before": run_exec.head(ctx.args.root)}
    ctx.journal["steps"].append(record)
    _save(ctx, "running")
    values = {"role": step.name, "budget": run_exec.BUDGET_USD,
              "model": run_exec.model_of(ctx.framework, ctx.config, ctx.harness, step.name, ctx.models),
              "prompt": run_exec.prompt(step.name, ctx.args.ticket, ctx.config, ctx.base, task)}
    log = ctx.path.parent / ctx.args.ticket / f"{step.n}-{step.name}.log"
    result = run_exec.run_role(ctx.framework, ctx.harness, ctx.adapter, values, ctx.args.root, log)
    record.update(state="done" if result.exit == 0 else "failed", ended=_now(), exit=result.exit,
                  head_after=run_exec.head(ctx.args.root), cost_usd=result.cost_usd, turns=result.turns,
                  session=result.session, log=str(log))
    _save(ctx, "running")
    return result


def _step(ctx: Context, step: run_plan.Step, tasks: list[dict[str, Any]]) -> tuple[str, str] | None:
    """Run one headless role step. Return (reason, detail) to stop, or None to go on."""
    task = next((item for item in tasks if item["id"] == step.task), None)
    before = _passes(ctx.progress)
    for attempt in (1, 2):  # a harness failure runs once more, in a new session
        result = _role(ctx, step, task)
        if result.exit == 0:
            break
    else:
        return "harness", f"{step.name} failed twice (exit {result.exit}). See {result.log}"
    if (changed := _undo_passes(ctx, before)):
        return "rule", f"{step.name} changed passes of {', '.join(changed)}. The runner restored it."
    if (files := run_exec.dirty(ctx.args.root)):
        return "rule", f"{step.name} left files that are not committed: {', '.join(line[3:] for line in files[:5])}"
    return None


def _pause(step: run_plan.Step) -> tuple[str, str] | None:
    """Return why a step needs a person, or None for a headless role."""
    if step.kind == "gate":
        return "gate", f"{step.name} needs a person. Read the work, then start the next step with --from."
    if step.kind == "checks":
        return "gate", "G3: run stone verify. The runner runs it from S9c."
    if step.interactive:
        return "interactive", f"Start the {step.name} yourself, then use --from for the next step."
    return None


def execute(ctx: Context, steps: list[run_plan.Step]) -> int:
    """Run the steps in order. Return 0 if all ran, 3 if a person must act, 1 if a step failed."""
    progress = run_plan.read_progress(ctx.progress) if ctx.progress.is_file() else []
    for step in steps:
        if (why := _pause(step)):
            _save(ctx, "paused", step, *why)
            print(f"Paused at step {step.n} ({step.label()}): {why[1]}")
            return 3
        print(f"Step {step.n}: {step.label()}")
        if (why := _step(ctx, step, progress)):
            _save(ctx, "failed", step, *why)
            print(f"Stopped at step {step.n}: {why[0]}. {why[1]}")
            return 1
    _save(ctx, "done")
    print(f"Done: {len(steps)} step(s). Next: stone pr-create --body-file <file>")
    return 0


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _start(args: argparse.Namespace, framework: Path, profile: dict[str, Any]) -> Context:
    """Check the inputs of a real run. Raise RunStartError (exit 2) if it cannot start."""
    config = deliver.config_of(args.root)
    harness = str(config.get("harness") or "")
    try:
        adapter = run_adapter.load(framework, harness)
    except run_adapter.AdapterError as error:
        raise RunStartError(str(error)) from error
    if (files := run_exec.dirty(args.root)):
        raise RunStartError("The tree is not clean. Commit or stash these files first: "
                            + ", ".join(line[3:] for line in files[:5]))
    base = "origin/" + deliver.find_base(args.root, config, None)
    models = dict(item.split("=", 1) for item in args.model or [] if "=" in item)
    journal = run_journal.new(args.ticket, profile, base, deliver.current_branch(args.root), harness,
                           str(config.get("framework_version") or ""))
    return Context(args, framework, harness, adapter, config, base, journal,
                   run_journal.path_of(args.root, args.ticket), run_plan.progress_path(args.root, config, args.ticket),
                   models)


def run(args: argparse.Namespace) -> int:
    """Run `stone run`. With --dry-run it prints the steps. Without it, it starts each headless role."""
    framework = args.framework or args.root / "framework"
    try:
        profile, steps, note = plan_of(args.root, framework, args.profile, args.ticket, args.start, args.end,
                                       args.task)
        if args.dry_run:
            return _dry(args, profile, steps, note)
        return execute(_start(args, framework, profile), steps)
    except (run_plan.RunPlanError, RunStartError, run_journal.JournalError) as error:
        print(f"stone run: {error}")
        return 2


def _dry(args: argparse.Namespace, profile: dict[str, Any], steps: list[run_plan.Step], note: str) -> int:
    print(f"Plan of {args.profile} for {args.ticket}: {len(steps)} step(s). Nothing starts.")
    for step in steps:
        print(f"  {step.n}. {describe(step, profile.get('gates') or {})}")
    if note:
        print(note)
    return 0


def status(args: argparse.Namespace) -> int:
    """Run `stone run-status`: print the journal and the `passes` of each task. Change nothing."""
    try:
        data = run_journal.read(run_journal.path_of(args.root, args.ticket))
        print("\n".join(run_journal.summary(data)) if data else f"No run of {args.ticket} has started.")
        progress = run_plan.progress_path(args.root, deliver.config_of(args.root), args.ticket)
        for item in run_plan.read_progress(progress) if progress.is_file() else []:
            print(f"  task {item['id']}: passes {str(item['passes']).lower()}")
    except (run_journal.JournalError, run_plan.RunPlanError) as error:
        print(f"stone run-status: {error}")
        return 2
    return 0


def add_parser(commands: Any) -> None:
    """Add `run` and `run-status` to the subparsers of the CLI."""
    runner = commands.add_parser("run", help="Start each role of a profile for one ticket (D150, D152).")
    runner.add_argument("profile", help="A profile id with a run key, for example single-ticket.")
    runner.add_argument("ticket", help="The ticket id. It is the <id> of the plan files.")
    runner.add_argument("--from", dest="start", metavar="STEP", help="First step: a role, a gate, or a stage.")
    runner.add_argument("--to", dest="end", metavar="STEP", help="Last step: a role, a gate, or a stage.")
    runner.add_argument("--task", help="Run one task of the progress file.")
    runner.add_argument("--model", action="append", metavar="ROLE=MODEL", help="Use a model for one role.")
    runner.add_argument("--dry-run", action="store_true", help="Print the steps. Start nothing.")
    runner.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    runner.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    state = commands.add_parser("run-status", help="Print the journal of a run and the passes of each task.")
    state.add_argument("ticket", help="The ticket id.")
    state.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
