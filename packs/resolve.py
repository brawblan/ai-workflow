#!/usr/bin/env python3
"""Resolve which pack skills are active, using config.yaml.

Usage: python3 packs/resolve.py [--check]

Prints the active skills in priority order, and the skills that a higher
priority source shadows. With --check, exit 1 on a collision between two
default packs. A local skill that replaces a default is intended, so it passes.
Needs PyYAML, the same dependency as the stone CLI.
"""

from __future__ import annotations

import argparse
import sys
from fnmatch import fnmatch
from pathlib import Path

import yaml

PACKS = Path(__file__).resolve().parent


def is_disabled(rel: str, patterns: list[str]) -> bool:
    """Return True if a path, relative to packs/, matches a disabled entry."""
    for pat in patterns:
        if rel == pat or rel.startswith(pat + "/") or fnmatch(rel, pat):
            return True
    return False


def skill_name(skill_md: Path) -> str:
    """Return the name from the SKILL.md frontmatter, or the folder name."""
    lines = skill_md.read_text(encoding="utf-8").splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            if line.startswith("name:"):
                return line.split(":", 1)[1].strip()
    return skill_md.parent.name


def find_skills(source: str) -> list[Path]:
    """Return SKILL.md files for one source folder under packs/."""
    base = PACKS / source
    if not base.is_dir():
        return []
    return sorted(base.rglob("SKILL.md"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 on shadowed skills")
    args = parser.parse_args()

    config = yaml.safe_load((PACKS / "config.yaml").read_text(encoding="utf-8")) or {}
    order = config.get("order") or []
    disabled = config.get("disabled") or []

    seen: dict[str, tuple[str, str]] = {}
    active: list[tuple[str, str, str]] = []
    shadowed: list[tuple[str, str, str]] = []

    for source in order:
        for skill_md in find_skills(source):
            rel = skill_md.parent.relative_to(PACKS).as_posix()
            if is_disabled(rel, disabled):
                continue
            name = skill_name(skill_md)
            if name in seen:
                shadowed.append((name, rel, seen[name][0]))
                continue
            seen[name] = (rel, source)
            active.append((name, source, rel))

    print(f"Active skills: {len(active)}")
    for name, source, rel in active:
        print(f"  {name:<40} {rel}")
    if shadowed:
        print(f"\nShadowed skills: {len(shadowed)}")
        for name, rel, winner in shadowed:
            print(f"  {name:<40} {rel}  (replaced by {winner})")

    unlisted = [p for p in PACKS.iterdir() if p.is_dir() and p.name not in order and not p.name.startswith(".")]
    if unlisted:
        names = ", ".join(sorted(p.name for p in unlisted))
        print(f"\nNot in order, so not loaded: {names}")

    # A local skill that replaces a default is intended. Any other shadowing is a collision.
    collisions = [s for s in shadowed if seen[s[0]][1] != "local"]
    return 1 if (args.check and collisions) else 0


if __name__ == "__main__":
    sys.exit(main())
