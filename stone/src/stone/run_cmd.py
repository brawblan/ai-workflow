"""`stone run` and `stone run-status`: the role runner (D150). This part plans a run and reads its journal."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from stone import deliver, run_journal, run_plan

DRY_NOTE = ("The runner does not start a role yet: it needs the adapter file run.yaml. "
            "Use --dry-run to see the plan.")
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


def run(args: argparse.Namespace) -> int:
    """Run `stone run`. This part supports only --dry-run."""
    try:
        profile, steps, note = plan_of(args.root, args.framework or args.root / "framework", args.profile,
                                       args.ticket, args.start, args.end, args.task)
    except run_plan.RunPlanError as error:
        print(f"stone run: {error}")
        return 2
    if not args.dry_run:
        print(f"stone run: {DRY_NOTE}")
        return 2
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
        if progress.is_file():
            for item in run_plan.read_progress(progress):
                print(f"  task {item['id']}: passes {str(item['passes']).lower()}")
    except (run_journal.JournalError, run_plan.RunPlanError) as error:
        print(f"stone run-status: {error}")
        return 2
    return 0


def add_parser(commands: Any) -> None:
    """Add `run` and `run-status` to the subparsers of the CLI."""
    runner = commands.add_parser("run", help="Start each role of a profile for one ticket (D150).")
    runner.add_argument("profile", help="A profile id with a run key, for example single-ticket.")
    runner.add_argument("ticket", help="The ticket id. It is the <id> of the plan files.")
    runner.add_argument("--from", dest="start", metavar="STEP", help="First step: a role, a gate, or a stage.")
    runner.add_argument("--to", dest="end", metavar="STEP", help="Last step: a role, a gate, or a stage.")
    runner.add_argument("--task", help="Run one task of the progress file.")
    runner.add_argument("--dry-run", action="store_true", help="Print the steps. Start nothing.")
    runner.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    runner.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    state = commands.add_parser("run-status", help="Print the journal of a run and the passes of each task.")
    state.add_argument("ticket", help="The ticket id.")
    state.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
