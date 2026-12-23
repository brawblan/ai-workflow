"""`stone run` and `stone run-status`: the role runner (D150, D152). This part starts the headless roles."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone import approval_check, approvals, deliver, gate, ready_check, run_adapter, run_exec, run_journal, run_lock, run_plan, verify


class RunStartError(Exception):
    """The run cannot start. The command exits with 2."""


GATE_TEXT = {"check": "a program checks it", "human": "pause: a person decides", "skip": "no action",
             "agent": "no pause: an agent passes it after the PR checks and a review"}


def _gates(config: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """Return the gates of the profile. G4 is `agent` if the repo lets an agent pass it (D138, D162)."""
    gates = dict(profile.get("gates") or {})
    if gates.get("G4") == "human" and approvals.step(config, "g4")["approver"] == "agent":
        gates["G4"] = "agent"
    return gates


def describe(step: run_plan.Step, gates: dict[str, Any]) -> str:
    """Return one line of the plan for a step."""
    if step.kind == "gate":
        return f"{step.label()}: {GATE_TEXT.get(str(gates.get(step.name)), str(gates.get(step.name)))}"
    if step.kind == "checks":
        return f"{step.label()}: K6 and the checks of stone verify. If one fails, run {step.on_fail}."
    if step.kind == "expect":
        return f"{step.label()}: the checks of stone verify must {step.name}. If not, the run stops."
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
    profile: dict[str, Any]
    max_loops: int
    resumed: bool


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


def _role(ctx: Context, step: run_plan.Step, task: dict[str, Any] | None, extra: str = "") -> run_exec.Result:
    """Run the role once. Record the step in the journal before and after."""
    record = {"n": step.n, "kind": "role", "role": step.name, "task": step.task, "state": "running",
              "started": _now(), "head_before": run_exec.head(ctx.args.root)}
    ctx.journal["steps"].append(record)
    _save(ctx, "running")
    values = {"role": step.name, "budget": run_exec.BUDGET_USD,
              "model": run_exec.model_of(ctx.framework, ctx.config, ctx.harness, step.name, ctx.models),
              "prompt": run_exec.prompt(step.name, ctx.args.ticket, ctx.config, ctx.base, task, extra)}
    log = ctx.path.parent / ctx.args.ticket / f"{step.n}-{step.name}-{len(ctx.journal['steps'])}.log"
    result = run_exec.run_role(ctx.framework, ctx.harness, ctx.adapter, values, ctx.args.root, log)
    record.update(state="done" if result.exit == 0 else "failed", ended=_now(), exit=result.exit,
                  head_after=run_exec.head(ctx.args.root), cost_usd=result.cost_usd, turns=result.turns,
                  session=result.session, log=str(log))
    _save(ctx, "running")
    return result


def _step(ctx: Context, step: run_plan.Step, tasks: list[dict[str, Any]], extra: str = "") -> tuple[str, str] | None:
    """Run one headless role step. Return (reason, detail) to stop, or None to go on."""
    task = next((item for item in tasks if item["id"] == step.task), None)
    before = _passes(ctx.progress)
    for _ in (1, 2):  # a harness failure runs once more, in a new session
        result = _role(ctx, step, task, extra)
        if result.exit == 0:
            break
    else:
        return "harness", f"{step.name} failed twice (exit {result.exit}). See {result.log}"
    if (changed := _undo_passes(ctx, before)):
        return "rule", f"{step.name} changed passes of {', '.join(changed)}. The runner restored it."
    if (files := run_exec.dirty(ctx.args.root)):
        return "rule", f"{step.name} left files that are not committed: {', '.join(line[3:] for line in files[:5])}"
    if step.name == "reviewer" and _high(result.report):
        return "failure", f"The reviewer reported a finding with severity high. Read {result.log}."
    return None


def _high(report: str) -> bool:
    return any(approval_check.HIGH_FINDING.search(line) and not approval_check.NEGATION.search(line)
               for line in report.splitlines())


def _k6(ctx: Context) -> list[gate.Step]:
    """Return the K6 step, or no step if K6 is off or its script is not in the repo."""
    script = ctx.args.root / gate.CHECKS / "protected_paths.py"
    off = (ctx.config.get("commits") or {}).get("trailers") == "none" or not script.is_file()
    return [] if off else [gate.Step("K6 protected paths", [sys.executable, str(script), ctx.base])]


def _result(step: run_plan.Step, passed: bool) -> str:
    if step.kind == "expect":
        return "met" if passed == (step.name == "pass") else "unmet"
    return "pass" if passed else "fail"


def _checks(ctx: Context, step: run_plan.Step, loop: int) -> tuple[bool, str]:
    """Run K6 and the checks of `stone verify`. Return (passed, the output to show a role).

    An `expect` step runs the same checks without K6, because the tester changes tests on purpose."""
    record = {"n": step.n, "kind": step.kind, "gate": "G3", "task": step.task, "loop": loop, "state": "running",
              "started": _now(), "head": run_exec.head(ctx.args.root)}
    ctx.journal["steps"].append(record)
    name = "expect" if step.kind == "expect" else "G3"
    log = ctx.path.parent / ctx.args.ticket / f"{step.n}-{name}-{loop}.log"
    out = io.StringIO()
    k6 = [] if step.kind == "expect" else _k6(ctx)
    for item in k6:
        gate.run_step(ctx.args.root, item)
    with contextlib.redirect_stdout(out):
        code = verify.run(ctx.args.root, ctx.base, log, False)
    passed = code == 0 and all(item.passed for item in k6)
    text = "\n".join([f"{s.name}: FAIL\n{s.output}" for s in k6 if not s.passed] + [out.getvalue()])
    record.update(state="done", ended=_now(), result=_result(step, passed), log=str(log))
    _save(ctx, "running")
    return passed, text[-3000:]


def _expect(ctx: Context, step: run_plan.Step) -> tuple[str, str] | None:
    """Run the checks once. Stop the run if the result is not the one that the profile expects."""
    passed, text = _checks(ctx, step, 1)
    if passed == (step.name == "pass"):
        return None
    if step.name == "fail":
        return "failure", ("The checks pass, so the test does not show the defect. Send the issue back to triage. "
                           "The log is " + ctx.journal["steps"][-1]["log"])
    last = text.splitlines()[-1] if text else ""
    return "failure", f"The checks fail on the old code. The tests do not describe the current behavior. {last}"


def _g3(ctx: Context, step: run_plan.Step, tasks: list[dict[str, Any]]) -> tuple[str, str] | None:
    """Run G3. If it fails, start `on_fail` with the output and run G3 again. Stop at the loop cap."""
    loop = _records(ctx, step, "checks")
    while True:
        loop += 1
        passed, text = _checks(ctx, step, loop)
        if passed:
            return _passed(ctx, step)
        if loop >= ctx.max_loops:
            return "loop_cap", f"G3 failed {loop} times. passes stays false. {text.splitlines()[-1] if text else ''}"
        fix = run_plan.Step(step.n, "role", step.on_fail or "implementer", step.task)
        if (why := _step(ctx, fix, tasks, f"G3 failed. Fix the checks. The output was: {text}")):
            return why


def _records(ctx: Context, step: run_plan.Step, kind: str) -> int:
    return sum(1 for r in ctx.journal["steps"] if r["kind"] == kind and r["n"] == step.n and r.get("task") == step.task)


def _passed(ctx: Context, step: run_plan.Step) -> None:
    """G3 passed. Set `passes` of the task. Only the runner does this (rule 1)."""
    if step.task:
        run_plan.set_passes(ctx.progress, step.task, True)


def _gate(ctx: Context, step: run_plan.Step) -> tuple[str, str] | None:
    """Return why a gate needs a person, or None. A `check` gate G1 reads the ticket file."""
    value = _gates(ctx.config, ctx.profile).get(step.name)
    tickets = ctx.config.get("tickets") or {}
    if value in ("skip", "agent"):
        return None
    if value == "check" and tickets.get("source") == "file" and tickets.get("path") \
            and ctx.profile["id"] in ready_check.PROFILE_FIELDS:
        path = ctx.args.root / str(tickets["path"]).replace("{id}", ctx.args.ticket)
        found = ready_check.check_text(path.read_text(encoding="utf-8") if path.is_file() else "", str(path),
                                       ctx.profile["id"])
        return None if not found else ("gate", f"{step.name}: the ticket is not ready: {found[0].message} Start the shaper.")
    return "gate", f"{step.name} needs a person. Read the work, then start the next step with --from."


def _pause(step: run_plan.Step) -> tuple[str, str] | None:
    """Return why an interactive role needs a person, or None for a headless role."""
    return ("interactive", f"Start the {step.name} yourself, then use --from for the next step.") if step.interactive else None


def _finished(ctx: Context, step: run_plan.Step) -> bool:
    """Return True if the journal says that a resumed run already did this step, and its work is still there."""
    mine = [r for r in ctx.journal["steps"] if r["n"] == step.n and r.get("task") == step.task and r["kind"] == step.kind]
    last = mine[-1] if mine else {}
    if step.kind == "role":
        return last.get("state") == "done" and run_exec.is_ancestor(ctx.args.root, last.get("head_after", ""))
    return (step.kind in ("checks", "expect") and last.get("result") in ("pass", "met")
            and last.get("head") == run_exec.head(ctx.args.root))


def _next(ctx: Context, step: run_plan.Step, progress: list[dict[str, Any]]) -> tuple[str, str] | None:
    """Return (reason, detail) if the step stops the run. A reason of `gate` or `interactive` is a pause."""
    if step.kind == "gate":
        return _gate(ctx, step)
    if (why := _pause(step)):
        return why
    if step.kind == "expect":
        return _expect(ctx, step)
    return _g3(ctx, step, progress) if step.kind == "checks" else _step(ctx, step, progress)


def execute(ctx: Context, steps: list[run_plan.Step]) -> int:
    """Run the steps in order. Return 0 if all ran, 3 if a person must act, 1 if a step failed."""
    progress = run_plan.read_progress(ctx.progress) if ctx.progress.is_file() else []
    for step in steps:
        if ctx.resumed and _finished(ctx, step):
            print(f"Step {step.n}: {step.label()}: done before.")
            continue
        print(f"Step {step.n}: {step.label()}")
        try:
            why = _next(ctx, step, progress)
        except gate.GateError as error:
            why = ("failure", str(error))
        if why:
            pause = why[0] in ("gate", "interactive")
            _save(ctx, "paused" if pause else "failed", step, *why)
            print(f"{'Paused' if pause else 'Stopped'} at step {step.n}: {why[0]}. {why[1]}")
            return 3 if pause else 1
    _save(ctx, "done")
    print(f"Done: {len(steps)} step(s). Next: stone pr-create --body-file <file>")
    return 0


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _journal(ctx_args: argparse.Namespace, profile: dict[str, Any], path: Path, base: str, config: dict[str, Any],
             harness: str) -> tuple[dict[str, Any], bool]:
    """Return the journal of this run and whether it continues an old one."""
    old = None if ctx_args.restart else run_journal.read(path)
    if ctx_args.resume and not old:
        raise RunStartError(f"No journal of {ctx_args.ticket} to resume. Start the run without --resume.")
    if old and old["status"] != "done":
        for record in old["steps"]:  # a record that is still running is a crash: its session is gone
            record["state"] = "failed" if record["state"] == "running" else record["state"]
        return old, True
    return run_journal.new(ctx_args.ticket, profile, base, deliver.current_branch(ctx_args.root), harness,
                           str(config.get("framework_version") or "")), False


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
    path = run_journal.path_of(args.root, args.ticket)
    journal, resumed = _journal(args, profile, path, base, config, harness)
    return Context(args, framework, harness, adapter, config, base, journal, path,
                   run_plan.progress_path(args.root, config, args.ticket),
                   dict(item.split("=", 1) for item in args.model or [] if "=" in item), profile, args.max_loops, resumed)


def run(args: argparse.Namespace) -> int:
    """Run `stone run`. With --dry-run it prints the steps. Without it, it starts each headless role."""
    framework = args.framework or args.root / "framework"
    try:
        profile, steps, note = plan_of(args.root, framework, args.profile, args.ticket, args.start, args.end,
                                       args.task)
        if args.dry_run:
            return _dry(args, profile, steps, note)
        ctx = _start(args, framework, profile)
        with run_lock.hold(ctx.path):
            return execute(ctx, steps)
    except (run_plan.RunPlanError, RunStartError, run_journal.JournalError, run_lock.Locked) as error:
        print(f"stone run: {error}")
        return 2


def _dry_config(root: Path) -> dict[str, Any]:
    """A dry run also works in a repo with no config file. It then shows the gates of the profile."""
    try:
        return gate.load_config(root)
    except gate.GateError:
        return {}


def _dry(args: argparse.Namespace, profile: dict[str, Any], steps: list[run_plan.Step], note: str) -> int:
    print(f"Plan of {args.profile} for {args.ticket}: {len(steps)} step(s). Nothing starts.")
    for step in steps:
        print(f"  {step.n}. {describe(step, _gates(_dry_config(args.root), profile))}")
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
    runner.add_argument("--max-loops", type=int, default=3, help="Most G3 runs for one task. Default 3.")
    again = runner.add_mutually_exclusive_group()
    again.add_argument("--resume", action="store_true", help="Continue a stopped run. The default if one exists.")
    again.add_argument("--restart", action="store_true", help="Delete the journal and start again. Keep passes.")
    runner.add_argument("--dry-run", action="store_true", help="Print the steps. Start nothing.")
    runner.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    runner.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    state = commands.add_parser("run-status", help="Print the journal of a run and the passes of each task.")
    state.add_argument("ticket", help="The ticket id.")
    state.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
