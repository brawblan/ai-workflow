"""`stone release`: the commands for the steps of the release checklist (D143).

`prep` writes the release date and the version strings. `notes` writes the release notes from
`upgrades.yaml`. Both work on the repo that holds `framework/upgrades.yaml`. `tag` and `verify` are in
`release_publish.py`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stone import upgrade

UPGRADES = Path("framework") / upgrade.FILE
# The files with the version of the framework, and the line of each. Group 1 is the text before the version.
VERSION_LINES: tuple[tuple[str, str], ...] = (
    ("stone/pyproject.toml", r'^(version = ")'),
    ("stone/src/stone/__init__.py", r'^(__version__ = ")'),
    ("README.md", r"^(Version )"),
    ("website/content/index.md", r"^(Version )"),
)
NUMBER = r"\d+\.\d+\.\d+"


class ReleaseError(Exception):
    """An input is not valid. The command wrote nothing."""


@dataclass(frozen=True)
class Change:
    """One file that the command writes."""

    path: str
    text: str
    what: str


def _read(root: Path, name: str) -> str:
    path = root / name
    if not path.is_file():
        raise ReleaseError(f"{name}: no file. Run the command in the root of the repo that holds framework/.")
    return path.read_text(encoding="utf-8")


def entry_of(root: Path, version: str) -> dict[str, Any]:
    """Return the `upgrades.yaml` entry of the version. Raise ReleaseError if there is none."""
    try:
        upgrade.parse(version)
        versions = upgrade.load(root / "framework")
    except upgrade.UpgradeError as error:
        raise ReleaseError(str(error)) from error
    for entry in versions:
        if str(entry.get("version")) == version:
            return entry
    raise ReleaseError(f"{UPGRADES}: no entry for {version}. Add the entry in a PR, then run the command again.")


def _version_change(root: Path, name: str, lead: str, version: str) -> Change | None:
    """Return the change of one version line, or None if the line has the version already."""
    text = _read(root, name)
    pattern = re.compile(lead + f"({NUMBER})", re.MULTILINE)
    if len(pattern.findall(text)) != 1:
        raise ReleaseError(f"{name}: expected one version line. Fix the file by hand, then run the command again.")
    new = pattern.sub(lambda match: match.group(1) + version, text)
    return None if new == text else Change(name, new, f"version {version}")


def _date_change(root: Path, entry: dict[str, Any], today: str) -> Change | None:
    """Return the change of `released` of the entry. A date that is set already stays."""
    version = str(entry["version"])
    if entry.get("released"):
        return None
    pattern = re.compile(rf"(^  - version: {re.escape(version)}$(?:(?!^  - version:).)*?^    released: )null[ \t]*$",
                         re.MULTILINE | re.DOTALL)
    text = _read(root, str(UPGRADES))
    new, count = pattern.subn(lambda match: match.group(1) + today, text, count=1)
    if not count:
        raise ReleaseError(f"{UPGRADES}: cannot find 'released: null' in the entry of {version}.")
    return Change(str(UPGRADES), new, f"released {today}")


def prep_changes(root: Path, version: str, today: str) -> list[Change]:
    """Return the changes that prepare the release. Raise ReleaseError if a file does not fit."""
    entry = entry_of(root, version)
    newest = str(upgrade.load(root / "framework")[0].get("version"))
    if newest != version:
        raise ReleaseError(f"{UPGRADES}: {version} is not the newest entry ({newest}). Release the newest entry.")
    changes = [_date_change(root, entry, today)]
    changes += [_version_change(root, name, lead, version) for name, lead in VERSION_LINES]
    return [change for change in changes if change]


def prep(root: Path, version: str, today: str, dry_run: bool) -> int:
    """Write the changes of `prep`, or only list them. Return 0."""
    changes = prep_changes(root, version, today)
    verb = "would write" if dry_run else "wrote"
    for change in changes:
        if not dry_run:
            (root / change.path).write_text(change.text, encoding="utf-8")
        print(f"{verb} {change.path}: {change.what}")
    if not changes:
        print(f"stone release prep: nothing to change. {version} is ready.")
    else:
        print(f"stone release prep: {len(changes)} file(s) {'would change' if dry_run else 'changed'}. "
              "Review the diff. Next: raise a plugin version if a skill changed, then open the PR into dev.")
    return 0


def _section(title: str, lines: list[str]) -> list[str]:
    return [f"### {title}", *lines, ""] if lines else []


def _config_lines(config: dict[str, Any]) -> list[str]:
    lines = [f"- New optional key `{item['key']}`. {item.get('note', '')}".rstrip() for item in config.get("added") or []]
    lines += [f"- Key `{item['from']}` is now `{item['to']}`." for item in config.get("renamed") or []]
    lines += [f"- Removed key `{item['key']}`. {item.get('note', '')}".rstrip() for item in config.get("removed") or []]
    return lines


def render_notes(entry: dict[str, Any]) -> str:
    """Return the release notes of an `upgrades.yaml` entry, in Markdown."""
    files = [f"- `{item['path']}` ({item['change']}). {item.get('note', '')}".rstrip() for item in entry.get("files") or []]
    steps = [f"{number}. {step}" for number, step in enumerate(entry.get("steps") or [], 1)]
    parts = [f"## Cornerstone {entry['version']}", "", str(entry.get("summary", "")).strip(), ""]
    parts += _section("Config changes", _config_lines(entry.get("config") or {}))
    parts += _section("Generated files", files) + _section("Upgrade steps", steps)
    return "\n".join(parts).rstrip() + "\n"


def notes(root: Path, version: str, output: Path | None) -> int:
    """Print the release notes, or write them to a file. Return 0."""
    text = render_notes(entry_of(root, version))
    if output is None:
        print(text, end="")
    else:
        output.write_text(text, encoding="utf-8")
        print(f"stone release notes: wrote {output}. Use it with: gh release create --notes-file {output}")
    return 0


def add_parser(commands: Any) -> None:
    """Add the release command group to the subparsers of the CLI."""
    release = commands.add_parser("release", help="Do the steps of the release checklist (D143).")
    sub = release.add_subparsers(dest="release_command", required=True)
    prep_cli = sub.add_parser("prep", help="Write the release date and the version strings. Writes files.")
    prep_cli.add_argument("version", help="The version to release, X.Y.Z. It must be the newest entry.")
    prep_cli.add_argument("--date", help="The release date, YYYY-MM-DD. Default: today, in UTC.")
    prep_cli.add_argument("--dry-run", action="store_true", help="List the changes. Write nothing.")
    notes_cli = sub.add_parser("notes", help="Write the release notes from the entry of upgrades.yaml.")
    notes_cli.add_argument("version", help="The version, X.Y.Z.")
    notes_cli.add_argument("--output", type=Path, help="The file to write. Default: print the notes.")
    for cli in (prep_cli, notes_cli):
        cli.add_argument("--root", type=Path, default=Path("."), help="Repo root. Default: '.'.")
    from stone import release_publish  # here, because release_publish imports this module
    release_publish.add_parsers(sub)


def _today(date: str | None) -> str:
    if date is None:
        return dt.datetime.now(dt.timezone.utc).date().isoformat()
    try:
        return dt.date.fromisoformat(date).isoformat()
    except ValueError as error:
        raise ReleaseError(f"'{date}' is not a date. Use YYYY-MM-DD.") from error


def main(args: argparse.Namespace) -> int:
    try:
        if args.release_command in ("tag", "verify"):
            from stone import release_publish  # here, because release_publish imports this module
            return release_publish.main(args)
        if args.release_command == "prep":
            return prep(args.root, args.version, _today(args.date), args.dry_run)
        return notes(args.root, args.version, args.output)
    except ReleaseError as error:
        print(f"stone release {args.release_command}: {error}", file=sys.stderr)
        return 2
