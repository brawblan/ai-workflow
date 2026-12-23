"""Command line for Cornerstone (`stone`)."""

from __future__ import annotations

import argparse
from pathlib import Path

from stone import __version__, hooks, links, oracle_guard, render, tests_check, verify
from stone.config import ConfigError, load
from stone.findings import report


def _check(args: argparse.Namespace) -> int:
    try:
        config = load(args.root)
        blocking = report(links.check(args.root, config), args.format)
        if render.render(args.root, check=True):
            print("stone check: the generated files are not up to date. Run stone render.")
            blocking += 1
    except (ConfigError, render.RenderError) as error:
        print(f"stone check: {error}")
        return 2
    print(f"stone check: {blocking} problem(s).")
    return 1 if blocking else 0


def _render(args: argparse.Namespace) -> int:
    try:
        return render.render(args.root, args.check, args.force)
    except (ConfigError, render.RenderError) as error:
        print(f"stone render: {error}")
        return 2


def _oracles(args: argparse.Namespace) -> int:
    lines = oracle_guard.run(args.root, args.base)
    for line in lines:
        print(line.text)
    return 1 if any(line.failed for line in lines) else 0


def _tests(args: argparse.Namespace) -> int:
    return tests_check.run(args.root, args.base, args.format)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stone", description="Cornerstone: oracles, one check, and one yes.")
    parser.add_argument("--version", action="version", version=f"stone {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    verify.add_parser(commands)

    oracles = commands.add_parser("check-oracles", help="Fail if the branch changes an existing oracle with no "
                                                        "recorded yes of the person.")
    oracles.add_argument("--base", required=True, help="The base ref, for example origin/dev.")
    oracles.set_defaults(run=_oracles)

    tests = commands.add_parser("check-tests", help="K27: fail if a required behavior of the approved testing "
                                                    "strategy has no test.")
    tests.add_argument("--base", help="The base ref. With it, a change that removes the approval fails too.")
    tests.set_defaults(run=_tests)

    check = commands.add_parser("check", help="Test the config, the links, and that the generated files are current.")
    check.set_defaults(run=_check)

    copy = commands.add_parser("render", help="Write the Cornerstone files into the repo, and remove the old ones.")
    copy.add_argument("--check", action="store_true", help="Write nothing. Exit with 1 if a file is not current.")
    copy.add_argument("--force", action="store_true", help="Replace or delete also the files that a person changed.")
    copy.set_defaults(run=_render)

    for command in (oracles, tests, check, copy):
        command.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    for command in (tests, check):
        command.add_argument("--format", choices=["text", "github"], default="text")
    hooks.add_parser(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    handlers = {"verify": verify.main, "hook": hooks.main}
    return handlers[args.command](args) if args.command in handlers else args.run(args)
