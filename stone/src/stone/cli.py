"""Command line for Cornerstone (`stone`)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from stone import (__version__, approval_check, deliver, dependency_check, eval_matrix, eval_picks, evals,
                   evidence_check, framework_check, gate, hooks, host_check, independent_check, oracle_guard, oracles_check, tests_check,
                   pr_create, ready_check, release, render, repo_rules, run_cmd, specialists, specs, state_check, upgrade,
                   usage, verify, workflow_check, writing_check)
from stone.findings import report


def _add_check_rules(commands: argparse._SubParsersAction) -> None:
    """Add the check-rules command: R1 to R4 and K9 (D78, D97, D98, D100, D103)."""
    rules = commands.add_parser(
        "check-rules", help="R1 to R4, K9: test the action pins, the plugin version, the event text "
             "in 'run', the commit format, and the complexity caps (D78, D97, D98, D100).")
    rules.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    rules.add_argument("--base", help="The base branch. Gives R2 (the plugin version bump), R4 "
                                      "(the commit format), and K9 (the caps of changed "
                                      "functions). Without it, only R1 and R3 run.")
    rules.add_argument("--skills", default=repo_rules.SKILLS, help="The skills folder, for R2.")
    rules.add_argument("--plugin-file", default=repo_rules.PLUGIN_FILE,
                       help="The plugin file with the version, for R2.")
    rules.add_argument("--skip-k9", action="store_true",
                       help="Do not run K9. For a release PR into main (D103).")
    rules.add_argument("--format", choices=["text", "github"], default="text")


def _add_check_oracles(commands: argparse._SubParsersAction) -> None:
    """Add the check-oracles command: run the oracles and their planted faults (D126)."""
    oracles = commands.add_parser(
        "check-oracles", help="Run each oracle of the 'oracles' folders on generated cases, and "
                              "require a failure for each planted fault (D126).")
    oracles.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    oracles.add_argument("--cases", type=int, default=oracles_check.DEFAULT_CASES,
                         help=f"Cases for each oracle. Default: {oracles_check.DEFAULT_CASES}.")
    oracles.add_argument("--base", help="Also fail if the branch changes an oracle of this base ref and no commit "
                                        "records the yes of a person in an Oracle-change trailer.")


def _check_oracles(args: argparse.Namespace) -> int:
    if args.cases < 1:
        print("check-oracles: --cases must be 1 or more.")
        return 2
    lines = oracle_guard.run(args.root, args.base) if args.base else []
    if not any(line.failed for line in lines):  # an oracle file is code: do not run a changed one with no yes
        lines += oracles_check.run(args.root, args.cases)
    for line in lines:
        print(line.text)
    failed = sum(1 for line in lines if line.failed)
    print(f"check-oracles: {failed} failure(s).")
    return 1 if failed else 0


def _add_more_commands(commands: argparse._SubParsersAction) -> None:
    """Add check-rules, check-oracles, usage, verify, check-host, release, deliver, pr-create, and pr-edit."""
    _add_check_rules(commands)
    _add_check_oracles(commands)
    _add_usage(commands)
    verify.add_parser(commands)
    host_check.add_parser(commands)
    release.add_parser(commands)
    deliver.add_parser(commands)
    run_cmd.add_parser(commands)
    hooks.add_parser(commands)
    for name, text in (("pr-create", "Check the PR body, then open the PR with gh."),
                       ("pr-edit", "Check the PR body, then edit the PR with gh.")):
        commands.add_parser(name, help=text, add_help=False)  # _parse sends these two to pr_create
    commands.add_parser("approval", help="Test the evidence of a step that an agent may pass.", add_help=False)


def _add_usage(commands: argparse._SubParsersAction) -> None:
    """Add the usage command: a token report from the local session transcripts (#297)."""
    use = commands.add_parser("usage", help="Report the token use of local session transcripts.")
    use.add_argument("paths", nargs="*", type=Path, metavar="PATH",
                     help="A transcript file or a folder. Default: the folders of this repo.")
    use.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    use.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    use.add_argument("--harness", help="The adapter. Default: 'harness' in the repo config.")
    use.add_argument("--since", type=date.fromisoformat, metavar="DATE",
                     help="Keep only the calls on or after this date (YYYY-MM-DD).")
    use.add_argument("--rebuild-tokens", type=int, default=usage.DEFAULT_REBUILD_TOKENS,
                     help="Cache writes above this count make a rebuild. Default: 30000.")
    use.add_argument("--json", action="store_true", help="Print JSON.")


def _usage(args: argparse.Namespace) -> int:
    try:
        harness = args.harness or yaml.safe_load(
            (args.root / ".cornerstone" / "config.yaml").read_text(encoding="utf-8"))["harness"]
    except (OSError, KeyError, TypeError, yaml.YAMLError):
        print("stone usage: give --harness, or set 'harness' in .cornerstone/config.yaml.")
        return 2
    try:
        print(usage.run(args.root, args.framework or args.root / "framework", str(harness),
                        args.paths, args.since, args.rebuild_tokens, args.json), end="")
    except usage.UsageError as error:
        print(f"stone usage: {error}")
        return 2
    return 0


def _parse(argv: list[str] | None) -> argparse.Namespace:
    """Parse argv."""
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in pr_create.COMMANDS:  # gh options pass through, so pr_create parses them
        return argparse.Namespace(command=argv[0], rest=argv[1:])
    if argv and argv[0] == "approval":  # approval_check has its own parser
        return argparse.Namespace(command="approval", rest=argv[1:])
    return _parser().parse_args(argv)


def _add_eval(commands: Any) -> None:
    run = commands.add_parser("eval", help="Run the eval of one component, with it and without it.")
    run.add_argument("component", nargs="?", help="The component ID, for example role.tester.")
    run.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    run.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    run.add_argument("--scenario", action="append", metavar="ID",
                     help="Run only this scenario. Repeat for more. Default: all.")
    run.add_argument("--variant", default="both",
                     help="'with', 'without', or 'both' (default). A guidance eval takes the names "
                          "in the 'variants' of its scenarios.")
    run.add_argument("--trials", type=int, default=1, help="Runs for each scenario and variant.")
    run.add_argument("--model", action="append", metavar="ID",
                     help="Default: the role model in the model profile. A model ID can name its "
                          "harness: <harness>:<model>. Repeat to run each model.")
    run.add_argument("--budget", help="The cost limit for each run. Default: 5. A harness with no "
                                      "cost limit ignores it, and the command says so.")
    run.add_argument("--timeout", type=int, default=1800, help="Seconds for each run.")
    run.add_argument("--run-config", type=Path,
                     help="The harness command file. Default: the eval.yaml of the adapter.")
    run.add_argument("--keep", action="store_true", help="Keep the workspace of each run.")
    run.add_argument("--summary", type=Path, action="append", metavar="RUNS_JSONL",
                     help="Print the result tables from a kept runs.jsonl. Start no run. "
                          "Repeat to join the runs of more components.")
    run.add_argument("--by", choices=["model"],
                     help="With --summary: one row for each component and model.")
    run.add_argument("--json", action="store_true", dest="as_json",
                     help="With --by: print the data as JSON.")
    run.add_argument("--picks", type=Path, metavar="MODEL_PROFILE",
                     help="With --summary and --by: mark the economy pick and the quality pick of "
                          "each role. The baseline is the role model in this model profile file.")
    run.add_argument("--check-only", action="store_true",
                     help="Validate the scenarios and list the runs. Start no run.")


def _add_scoped_check(commands: Any, name: str, help_text: str, base_help: str, all_help: str) -> None:
    """Add a check command that reads the PR body and the files of a PR (K24, K25)."""
    command = commands.add_parser(name, help=help_text)
    command.add_argument("body", help="The PR body file. Use '-' to read standard input.")
    scope = command.add_mutually_exclusive_group(required=True)
    scope.add_argument("--base", help=f"The base ref. {base_help}")
    scope.add_argument("--all", action="store_true", help=all_help)
    command.add_argument("--mode", choices=["warn", "block"], default="warn",
                         help="warn: report only (1.x). block: fail on findings.")
    command.add_argument("--format", choices=["text", "github"], default="text")


def _add_pr_checks(commands: Any) -> None:
    """Add the checks that read a PR: K24, K25, K26, and K27."""
    _add_scoped_check(commands, "check-workflows", "K24: report an unpinned tool in a CI workflow.",
                      "Read the workflows that the PR changes.", "Read each tracked workflow.")
    _add_scoped_check(commands, "check-states", "K25: report a state type that has no transition table.",
                      "Read the source files that the PR changes.", "Read each tracked source file.")
    _add_independent(commands)
    _add_tests(commands)


def _add_tests(commands: Any) -> None:
    tests = commands.add_parser("check-tests",
                                help="K27: report a required behavior of the testing strategy with no test (D163).")
    tests.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    tests.add_argument("--base", help="The base ref. With it, a changed spec delta needs tests too.")
    tests.add_argument("--format", choices=["text", "github"], default="text")


def _add_independent(commands: Any) -> None:
    independent = commands.add_parser("check-independent",
                                      help="K26: report a PR with no tester commit or no reviewer report.")
    independent.add_argument("body", help="The PR body file. Use '-' to read standard input.")
    independent.add_argument("--base", required=True, help="The base ref, for example origin/dev.")
    independent.add_argument("--mode", choices=["warn", "block"], default="warn",
                             help="warn: report only (1.x). block: fail on findings.")
    independent.add_argument("--format", choices=["text", "github"], default="text")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stone", description="Cornerstone CLI.")
    parser.add_argument("--version", action="version", version=f"stone {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="Validate the framework and the repo config.")
    check.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    check.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    check.add_argument("--links", choices=framework_check.LINK_MODES, default="default",
                       help="Link check scope. default: the Cornerstone files and "
                            "checks.links.paths. all: each Markdown file.")
    check.add_argument("--format", choices=["text", "github"], default="text")

    build = commands.add_parser("render", help="Write the generated files and the manifest.")
    build.add_argument("--root", type=Path, default=Path("."), help="Target repo. Default: '.'.")
    build.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    build.add_argument("--dry-run", action="store_true", help="Print the changes. Write nothing.")

    local = commands.add_parser(
        "gate", help="G3 on this machine (delivery: local): run K6, K7, and commands.all_checks.")
    local.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    local.add_argument("--base", help="The base branch. Default: origin/<branches.integration "
                                      "or branches.main>.")
    local.add_argument("--body", type=Path,
                       help="A file with the PR body, for the K7 profile line and waiver, and "
                            "for K20.")
    local.add_argument("--labels", default="", help="The PR labels, with commas. For K20.")
    local.add_argument("--split-checks", action="store_true",
                       help="Run each command of commands.all_checks that '&&' joins, and give "
                            "each its own row. A failure does not stop the next command.")

    special = commands.add_parser(
        "specialists", help="Find the specialist reviews that a change needs, and their reports.")
    special.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    special.add_argument("--base", help="The base branch. Default: origin/<branches.integration "
                                        "or branches.main>.")
    special.add_argument("--ticket", required=True, help="The ticket ID. It names the reports.")
    special.add_argument("--labels", default="", help="The labels of the ticket, with commas.")
    special.add_argument("--personas", default="", help="The persona IDs of the ticket, with commas.")

    k20 = commands.add_parser(
        "check-specialists", help="K20: fail on a blocking specialist finding or a missing report.")
    k20.add_argument("body", help="The PR body file. Use '-' to read standard input.")
    k20.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    k20.add_argument("--base", help="The base branch. Default: origin/<branches.integration "
                                    "or branches.main>.")
    k20.add_argument("--labels", default="", help="The PR labels, with commas.")
    k20.add_argument("--mode", choices=["warn", "block"], default="warn",
                     help="warn: report only (the first 2 weeks). block: fail on errors.")
    k20.add_argument("--format", choices=["text", "github"], default="text")

    up = commands.add_parser(
        "upgrade", help="Plan the move to a new Cornerstone version. --apply makes the move.")
    up.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    up.add_argument("--framework", type=Path, help="Framework folder. Default: <root>/framework.")
    up.add_argument("--to", metavar="VERSION",
                    help="The target version. Default: the newest released version.")
    up.add_argument("--apply", action="store_true",
                    help="Set framework_version and render. Stops if a person must act first.")

    spec = commands.add_parser("spec", help="Work with the specs of the repo.")
    spec_commands = spec.add_subparsers(dest="spec_command", required=True)
    spec_apply = spec_commands.add_parser(
        "apply", help="Apply the spec delta of one plan to the specs.")
    spec_apply.add_argument("plan", help="The plan ID: the delta is <plans>/<plan>.spec.md.")
    spec_apply.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    spec_sync = spec_commands.add_parser(
        "sync", help="After a merge: renumber the applied deltas, and write the specs again.")
    spec_sync.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")

    writing = commands.add_parser("check-writing",
                                  help="K17: test human-facing text against the writing standard.")
    writing.add_argument("paths", nargs="*", help="Files or folders to test in full.")
    writing.add_argument("--diff", metavar="BASE",
                         help="Also test the changed lines of Markdown files since BASE.")
    writing.add_argument("--root", type=Path, default=Path("."))
    writing.add_argument("--rules", type=Path, help="The STE rule file (ste.md).")
    writing.add_argument("--dictionary", type=Path, help="The project dictionary.")
    writing.add_argument("--exclude", action="append", default=[],
                         help="Glob of a path to skip. Repeat for more.")
    writing.add_argument("--mode", choices=["warn", "block"], default="warn",
                         help="warn: report only (the first 2 weeks). block: fail on errors.")
    writing.add_argument("--format", choices=["text", "github"], default="text")

    _add_more_commands(commands)

    evidence = commands.add_parser("check-evidence",
                                   help="K14: fail if a required PR section is missing or empty.")
    evidence.add_argument("body", help="The PR body file. Use '-' to read standard input.")
    evidence.add_argument("--section", action="append", metavar="NAME",
                          help="A required section. Repeat for more. Default: "
                               + ", ".join(evidence_check.DEFAULT_SECTIONS) + ".")
    evidence.add_argument("--mode", choices=["warn", "block"], default="warn",
                          help="warn: report only (the first 2 weeks). block: fail on findings.")
    evidence.add_argument("--format", choices=["text", "github"], default="text")

    deps = commands.add_parser("check-dependencies",
                               help="K23: report a new package that the PR body does not name.")
    deps.add_argument("body", help="The PR body file. Use '-' to read standard input.")
    deps.add_argument("--base", required=True, help="The base ref, for example origin/dev.")
    deps.add_argument("--mode", choices=["warn", "block"], default="warn",
                      help="warn: report only (1.x). block: fail on findings.")
    deps.add_argument("--format", choices=["text", "github"], default="text")

    _add_pr_checks(commands)

    ready = commands.add_parser("check-ready",
                                help="K21: report a Definition of Ready field that is missing or "
                                     "empty.")
    ready.add_argument("ticket", help="The ticket file or issue body. Use '-' to read standard "
                                      "input.")
    ready.add_argument("--profile", choices=sorted(ready_check.PROFILE_FIELDS),
                       help="The profile of the ticket. Default: the 'Profile: <id>' line of the "
                            "ticket.")
    ready.add_argument("--mode", choices=["warn", "block"], default="warn",
                       help="warn: report only (D82). block: fail on findings.")
    ready.add_argument("--format", choices=["text", "github"], default="text")

    _add_eval(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    handler = _HANDLERS.get(args.command)
    if handler:
        return handler(args)
    if args.command == "check":
        findings = framework_check.run(args.root, args.framework, args.links)
        blocking = report(findings, args.format)
        print(f"stone check: {len(findings)} finding(s).")
        return 1 if blocking else 0
    if args.command == "render":
        return _render(args.root, args.framework, args.dry_run)
    if args.command == "gate":
        return _gate(args.root, args.base, args.body, _split(args.labels), args.split_checks)
    if args.command == "spec":
        return _spec(args.root, args.spec_command, getattr(args, "plan", ""))
    if args.command == "check-evidence":
        return _check_evidence(args.body, args.section, args.mode, args.format)
    if args.command == "check-dependencies":
        return _check_dependencies(args.body, args.base, args.mode, args.format)
    if args.command == "check-workflows":
        return _check_workflows(args.body, None if args.all else args.base, args.mode, args.format)
    if args.command == "check-ready":
        return _check_ready(args.ticket, args.profile, args.mode, args.format)

    rules_path = args.rules or args.root / writing_check.DEFAULT_RULES
    dictionary = args.dictionary or args.root / writing_check.DEFAULT_DICTIONARY
    rules = writing_check.load_rules(rules_path, dictionary)
    if not args.paths and not args.diff:
        print("check-writing: give paths, --diff BASE, or both.")
        return 2
    findings = writing_check.run(args.root, args.paths, args.diff, rules,
                                 writing_check.DEFAULT_EXCLUDE + args.exclude)
    blocking = report(findings, args.format, warn_only=args.mode == "warn")
    errors = sum(1 for f in findings if f.severity == "error")
    print(f"K17: {errors} error(s), {len(findings) - errors} warning(s), mode {args.mode}.")
    return 1 if blocking else 0


def _check_rules(args: argparse.Namespace) -> int:
    try:
        findings = repo_rules.run(args.root, args.base, args.skills, args.plugin_file,
                                  complexity=not args.skip_k9)
    except subprocess.CalledProcessError as error:
        print(f"check-rules: git failed: {(error.stderr or '').strip()}")
        return 2
    blocking = report(findings, args.format)
    print(f"check-rules: {blocking} error(s).")
    return 1 if blocking else 0


def _gate(root: Path, base: str | None, body: Path | None, labels: list[str],
          split_checks: bool = False) -> int:
    try:
        steps, text = gate.run(root, base, body, labels=labels, split_checks=split_checks)
    except gate.GateError as error:
        print(f"stone gate: {error}")
        return 2
    print(text)
    failed = [step.name for step in steps if not (step.passed or step.skipped)]
    print(f"\nstone gate: {len(failed)} failed.", file=sys.stderr)
    return 1 if failed else 0


def _upgrade(args: argparse.Namespace) -> int:
    framework = args.framework or args.root / "framework"
    try:
        if args.apply:
            written = upgrade.apply(args.root, framework, args.to)
            print(f"stone upgrade: applied. {len(written)} file(s) written or in drift. Commit the "
                  "generated files alone, with the trailers 'Role: generator' and 'Actor: agent'.")
            return 0
        text, _, code = upgrade.plan(args.root, framework, args.to)
    except (upgrade.UpgradeError, render.RenderError) as error:
        print(f"stone upgrade: {error}")
        return 2
    print(text)
    return code


def _split(text: str) -> list[str]:
    return [item.strip() for item in text.split(",") if item.strip()]


def _specialists(args: argparse.Namespace) -> int:
    try:
        config = gate.load_config(args.root)
        rows, text = specialists.run(args.root, config, args.base or gate.default_base(config),
                                     _split(args.labels), _split(args.personas), args.ticket)
    except (gate.GateError, specialists.SpecialistError) as error:
        print(f"stone specialists: {error}")
        return 2
    print(text)
    return 1 if any(row.status != "reviewed" for row in rows) else 0


def _check_specialists(args: argparse.Namespace) -> int:
    try:
        text = sys.stdin.read() if args.body == "-" else Path(args.body).read_text(encoding="utf-8")
        config = gate.load_config(args.root)
    except (OSError, UnicodeDecodeError, gate.GateError) as error:
        print(f"check-specialists: {error}")
        return 2
    findings = specialists.check(args.root, config, args.base or gate.default_base(config), text,
                                 _split(args.labels), "<stdin>" if args.body == "-" else args.body)
    blocking = report(findings, args.format, warn_only=args.mode == "warn")
    print(f"K20: {len(findings)} finding(s), mode {args.mode}.")
    return 1 if blocking else 0


def _spec(root: Path, command: str, plan: str) -> int:
    try:
        changed = specs.apply(root, plan) if command == "apply" else specs.sync(root)
    except specs.SpecError as error:
        print(f"stone spec {command}: {error}")
        return 1
    for path in changed:
        print(f"wrote {path}")
    print(f"stone spec {command}: {len(changed)} file(s) changed. Commit them alone, with the "
          "trailers 'Role: generator' and 'Actor: agent' or 'Actor: human'.")
    return 0


def _check_evidence(body: str, sections: list[str] | None, mode: str, fmt: str) -> int:
    if body == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(body).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            reason = error.reason if isinstance(error, UnicodeDecodeError) else error.strerror
            print(f"check-evidence: cannot read {body}: {reason}")
            return 2
    findings = evidence_check.check_text(text, "<stdin>" if body == "-" else body, sections)
    blocking = report(findings, fmt, warn_only=mode == "warn")
    print(f"K14: {len(findings)} finding(s), mode {mode}.")
    return 1 if blocking else 0


def _check_dependencies(body: str, base: str, mode: str, fmt: str) -> int:
    if body == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(body).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            reason = error.reason if isinstance(error, UnicodeDecodeError) else error.strerror
            print(f"check-dependencies: cannot read {body}: {reason}")
            return 2
    try:
        findings = dependency_check.check(Path("."), base, text)
    except RuntimeError as error:
        print(f"check-dependencies: {error}")
        return 2
    blocking = report(findings, fmt, warn_only=mode == "warn")
    print(f"K23: {len(findings)} finding(s), mode {mode}.")
    return 1 if blocking else 0


def _check_workflows(body: str, base: str | None, mode: str, fmt: str) -> int:
    if body == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(body).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            reason = error.reason if isinstance(error, UnicodeDecodeError) else error.strerror
            print(f"check-workflows: cannot read {body}: {reason}")
            return 2
    try:
        findings = workflow_check.check(Path("."), base, text)
    except RuntimeError as error:
        print(f"check-workflows: {error}")
        return 2
    blocking = report(findings, fmt, warn_only=mode == "warn")
    if workflow_check.has_waiver(text):
        print("K24: notice: the PR body has a Waiver (K24) section. A human reviews each finding.")
    print(f"K24: {len(findings)} finding(s), mode {mode}.")
    return 1 if blocking else 0


def _check_states(body: str, base: str | None, mode: str, fmt: str) -> int:
    if body == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(body).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            reason = error.reason if isinstance(error, UnicodeDecodeError) else error.strerror
            print(f"check-states: cannot read {body}: {reason}")
            return 2
    try:
        findings = state_check.check(Path("."), base, text)
    except RuntimeError as error:
        print(f"check-states: {error}")
        return 2
    blocking = report(findings, fmt, warn_only=mode == "warn")
    if state_check.has_waiver(text):
        print("K25: notice: the PR body has a Waiver (K25) section. A human reviews each finding.")
    print(f"K25: {len(findings)} finding(s), mode {mode}.")
    return 1 if blocking else 0


def _check_ready(ticket: str, profile: str | None, mode: str, fmt: str) -> int:
    if ticket == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(ticket).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            reason = error.reason if isinstance(error, UnicodeDecodeError) else error.strerror
            print(f"check-ready: cannot read {ticket}: {reason}")
            return 2
    profile = profile or ready_check.find_profile(text)
    if profile not in ready_check.PROFILE_FIELDS:
        print(f"check-ready: no known profile ({profile or 'none'}). Add a 'Profile: <id>' line "
              "to the ticket, or use --profile.")
        return 2
    findings = ready_check.check_text(text, "<stdin>" if ticket == "-" else ticket, profile)
    blocking = report(findings, fmt, warn_only=mode == "warn")
    print(f"K21: {len(findings)} finding(s), profile {profile}, mode {mode}.")
    return 1 if blocking else 0


def _summary_runs(args: argparse.Namespace) -> list[evals.Run]:
    runs: list[evals.Run] = []
    for path in args.summary:
        found = evals.load_runs(path, args.root)
        for run in found:
            run.component = run.component or args.component or path.parent.name
        runs += found
    return runs


def _eval_summary(args: argparse.Namespace) -> int:
    try:
        runs = _summary_runs(args)
    except evals.EvalError as error:
        print(f"stone eval: {error}")
        return 2
    if args.picks and not args.by:
        print("stone eval: --picks needs --by model.")
        return 2
    if args.by:
        return _print_matrix(runs, args)
    if len(args.summary) > 1 or args.as_json:
        print("stone eval: give --by model to join runs files or to print JSON.")
        return 2
    print(evals.summary(args.component or args.summary[0].parent.name,
                        (args.model or ["unknown"])[0], runs), end="")
    return 0


def _print_matrix(runs: list[evals.Run], args: argparse.Namespace) -> int:
    try:
        print(_matrix(runs, args.as_json, args.picks), end="")
    except eval_picks.PicksError as error:
        print(f"stone eval: {error}")
        return 2
    return 0


def _matrix(runs: list[evals.Run], as_json: bool, profile: Path | None = None) -> str:
    found, counted = eval_matrix.rows(runs), eval_matrix.variants(runs)
    chosen = None
    if profile:
        harness, baselines = eval_picks.load_baselines(profile)
        chosen = eval_picks.picks(runs, harness, baselines, eval_picks.load_ceiling(profile))
    if as_json:
        return json.dumps(eval_matrix.as_json(found, counted, chosen), indent=2) + "\n"
    if chosen is None:
        return eval_matrix.text(found, counted)
    return eval_matrix.text(found, counted, eval_picks.marks(chosen)) + eval_picks.text(chosen)


def _eval_option_error(args: argparse.Namespace) -> str:
    """The message for a wrong option mix of a run, or an empty string."""
    if args.by or args.as_json or args.picks:
        return "--by, --json, and --picks need --summary."
    if not args.component:
        return "give a component ID, or use --summary."
    return "--trials must be 1 or more." if args.trials < 1 else ""


def _eval(args: argparse.Namespace) -> int:
    if args.summary:
        return _eval_summary(args)
    if message := _eval_option_error(args):
        print(f"stone eval: {message}")
        return 2
    try:
        runs, result = evals.run_eval(
            args.root, args.component, framework=args.framework, scenario_ids=args.scenario,
            variant=args.variant, trials=args.trials, models=args.model, budget=args.budget,
            timeout=args.timeout, run_config=args.run_config, keep=args.keep,
            check_only=args.check_only)
    except (evals.EvalError, render.RenderError) as error:
        print(f"stone eval: {error}")
        return 2
    if args.check_only:
        print("stone eval: the scenarios are valid.")
        return 0
    return _eval_report(runs, result, len(args.model or []) > 1)


def _eval_report(runs: list[evals.Run], result: str, matrix: bool) -> int:
    failed = [run for run in runs if run.variant not in ("without", "none") and not run.passed()]
    print(f"stone eval: {len(runs)} run(s), {len(failed)} failed with the component. "
          f"Results: {result}")
    if matrix:
        print(_matrix(runs, False), end="")
    return 1 if failed else 0


def _render(root: Path, framework: Path | None, dry_run: bool) -> int:
    try:
        result = render.render(root, framework, dry_run)
    except render.RenderError as error:
        print(f"stone render: {error}")
        return 1
    print(f"stone render: {len(result.wrote)} written, {len(result.skipped)} skipped, "
          f"{len(result.drift)} drift.")
    if result.drift:
        print("Drift: a person changed generated content. Restore it, or move the change to "
              "the repo config, delete the file, and render again.")
    return result.exit_code


# The commands whose handler takes only the parsed arguments.
_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "pr-create": lambda args: pr_create.main(args.command, args.rest),
    "pr-edit": lambda args: pr_create.main(args.command, args.rest),
    "approval": lambda args: approval_check.main(args.rest),
    "upgrade": _upgrade,
    "specialists": _specialists,
    "check-specialists": _check_specialists,
    "check-rules": _check_rules,
    "check-oracles": _check_oracles,
    "eval": _eval,
    "usage": _usage,
    "verify": verify.main,
    "check-host": host_check.main,
    "release": release.main,
    "deliver": deliver.main,
    "run": run_cmd.run,
    "run-status": run_cmd.status,
    "hook": hooks.main,
    "check-tests": lambda args: tests_check.run(args.root, args.base, args.format),
    "check-independent": lambda args: independent_check.run(args.body, args.base, args.mode, args.format),
    "check-states": lambda args: _check_states(args.body, None if args.all else args.base,
                                               args.mode, args.format),
}
